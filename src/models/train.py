"""Train the CNN on split==train, early-stop on split==val, report species accuracy on split==test."""

import argparse
import copy
import json
import logging
import time
from pathlib import Path

import numpy as np
import pandas as pd
import torch
from Bio import SeqIO
from torch.nn import functional as F
from torch.utils.data import DataLoader, TensorDataset, WeightedRandomSampler

from src.models.augment import MAX_SUB_RATE, augment
from src.models.calibrate import calibrate, tune_rank_taus
from src.models.cnn import CNN
from src.models.encoding import PAD, to_index
from src.utils.device import get_device, set_seed

log = logging.getLogger(__name__)
LENGTH, COPIES, BATCH, PATIENCE = 220, 20, 256, 5
AUG_CALIBRATION_COPIES = 5


def load_reference(reference_dir: Path) -> pd.DataFrame:
    seqs = {r.id: str(r.seq) for r in SeqIO.parse(reference_dir / "reference.fasta", "fasta")}
    tax = pd.read_csv(reference_dir / "reference_taxonomy.tsv", sep="\t", dtype=str)
    split = pd.read_csv(reference_dir / "split.tsv", sep="\t", dtype=str)
    df = tax.merge(split, on="accession")
    df["seq"] = df["accession"].map(seqs)
    return df


def to_onehot(idx: torch.Tensor) -> torch.Tensor:
    """(batch, length) uint8 indices -> (batch, 4, length) float; N/padding (index 4) become all zeros."""
    return F.one_hot(idx.long(), PAD + 1)[..., :4].permute(0, 2, 1).float()


def _encode(seqs: list[str]) -> torch.Tensor:
    return torch.from_numpy(np.stack([to_index(s, LENGTH) for s in seqs]))


@torch.no_grad()
def evaluate(model: CNN, idx: torch.Tensor, y: torch.Tensor, device: str) -> tuple[float, float]:
    """Mean cross-entropy and accuracy, no augmentation."""
    model.eval()
    loss = correct = 0.0
    for i in range(0, len(y), 512):
        logits = model(to_onehot(idx[i:i + 512].to(device)))
        yb = y[i:i + 512].to(device)
        loss += F.cross_entropy(logits, yb, reduction="sum").item()
        correct += (logits.argmax(1) == yb).sum().item()
    return loss / len(y), correct / len(y)


@torch.no_grad()
def get_logits(model: CNN, idx: torch.Tensor, device: str) -> torch.Tensor:
    model.eval()
    return torch.cat([model(to_onehot(idx[i:i + 512].to(device))).cpu() for i in range(0, len(idx), 512)])


def train(reference_dir: Path, seed: int = 0, epochs: int = 30, max_sub_rate: float = MAX_SUB_RATE,
          aug_calibration: bool = False) -> Path:
    """Trains on split==train, calibrates on split==val (T13), writes reference_dir/model/. Returns that dir.

    max_sub_rate: upper bound of the training substitution rate (saved in config.json). aug_calibration: fit the
    temperature on AUG_CALIBRATION_COPIES augmented copies of each val sequence instead of the clean ones (tau,
    tau_genus and tau_family are still chosen on clean val + held-out tuning sequences)."""
    reference_dir = Path(reference_dir)
    set_seed(seed)
    rng = np.random.default_rng(seed)
    device = get_device()
    df = load_reference(reference_dir)

    species = sorted(df.loc[df["split"] == "train", "species"].unique())
    cls = {s: i for i, s in enumerate(species)}
    tr, va, te = (df[df["split"] == s] for s in ("train", "val", "test"))
    va, te = va[va["species"].isin(cls)], te[te["species"].isin(cls)]  # held-out species are never classes
    log.info("classes %d | train %d val %d test %d | device %s", len(species), len(tr), len(va), len(te), device)

    y_tr = np.array([cls[s] for s in tr["species"]])
    val_idx, val_y = _encode(va["seq"].tolist()), torch.tensor([cls[s] for s in va["species"]])
    test_idx, test_y = _encode(te["seq"].tolist()), torch.tensor([cls[s] for s in te["species"]])

    model = CNN(len(species)).to(device)
    opt = torch.optim.AdamW(model.parameters(), lr=1e-3, weight_decay=1e-4)
    steps = epochs * int(np.ceil(len(tr) * COPIES / BATCH))
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=steps)
    weight = 1.0 / np.bincount(y_tr)[y_tr]  # class-balanced sampling

    best, best_state, bad, epochs_run, t0 = np.inf, None, 0, 0, time.time()
    for epoch in range(epochs):
        # fresh augmentation every epoch: COPIES augmented reads per training sequence
        reads = [augment(s, rng, max_sub_rate) for s in tr["seq"] for _ in range(COPIES)]
        ds = TensorDataset(_encode(reads), torch.from_numpy(np.repeat(y_tr, COPIES)))
        w = torch.from_numpy(np.repeat(weight, COPIES))
        gen = torch.Generator().manual_seed(seed * 1000 + epoch)
        loader = DataLoader(ds, batch_size=BATCH, sampler=WeightedRandomSampler(w, len(ds), generator=gen))
        model.train()
        total = 0.0
        for xb, yb in loader:
            opt.zero_grad()
            loss = F.cross_entropy(model(to_onehot(xb.to(device))), yb.to(device))
            loss.backward()
            opt.step()
            sched.step()
            total += loss.item() * len(yb)
        epochs_run += 1
        msg = f"epoch {epoch + 1}/{epochs} train_loss {total / len(ds):.4f}"
        if len(va):
            val_loss, val_acc = evaluate(model, val_idx, val_y, device)
            msg += f" val_loss {val_loss:.4f} val_acc {val_acc:.3f}"
            if val_loss < best:
                best, best_state, bad = val_loss, copy.deepcopy(model.state_dict()), 0
            else:
                bad += 1
        log.info("%s (%.0fs)", msg, time.time() - t0)
        if bad >= PATIENCE:
            log.info("early stop: no val improvement for %d epochs", PATIENCE)
            break
    train_time = time.time() - t0
    if best_state is not None:
        model.load_state_dict(best_state)

    test_acc = evaluate(model, test_idx, test_y, device)[1] if len(te) else float("nan")
    log.info("species-level test accuracy %.4f (n=%d) | %d epochs | train time %.0fs on %s",
             test_acc, len(te), epochs_run, train_time, device)

    # T13: temperature on val; tau on val + a seeded half of the held-out species (the other half stays
    # untouched for evaluation of the novelty experiments)
    temperature, tau, tau_species, cal, rank_taus = {"T": 1.0}, 0.7, [], {}, {}
    if len(va):
        held = df[df["split"] == "heldout"]
        held_species = sorted(held["species"].unique())
        tau_species = sorted(np.random.default_rng(seed + 1).choice(
            held_species, size=len(held_species) // 2, replace=False).tolist()) if held_species else []
        held_idx = _encode(held.loc[held["species"].isin(tau_species), "seq"].tolist()) if tau_species else None
        fit_logits = fit_y = None
        if aug_calibration:
            aug = [augment(s, rng, max_sub_rate) for s in va["seq"] for _ in range(AUG_CALIBRATION_COPIES)]
            fit_logits, fit_y = get_logits(model, _encode(aug), device), val_y.repeat_interleave(AUG_CALIBRATION_COPIES)
        val_logits = get_logits(model, val_idx, device)
        held_logits = get_logits(model, held_idx, device) if held_idx is not None else None
        cal = calibrate(val_logits, val_y, held_logits,
                        get_logits(model, test_idx, device) if len(te) else None, test_y if len(te) else None,
                        fit_logits, fit_y)
        tau = cal["tau"]
        tg, tf, sweeps = tune_rank_taus(val_logits, va["species"].tolist(), held_logits,
                                        held.loc[held["species"].isin(tau_species), "species"].tolist(),
                                        cal["T"], species, df, tau)
        rank_taus = {"tau_genus": tg, "tau_family": tf, **sweeps}
        temperature = {k: v for k, v in cal.items() if k not in ("tau", "tau_sweep")}
        log.info("calibration: T=%.3f | val ECE %.4f -> %.4f | NLL %.4f -> %.4f | test ECE %.4f -> %.4f | tau %.2f",
                 cal["T"], cal["ece_before"], cal["ece_after"], cal["nll_before"], cal["nll_after"],
                 cal.get("test_ece_before", float("nan")), cal.get("test_ece_after", float("nan")), tau)

    out = reference_dir / "model"
    out.mkdir(exist_ok=True)
    torch.save({k: v.cpu() for k, v in model.state_dict().items()}, out / "model.pt")
    (out / "labels.json").write_text(json.dumps(dict(enumerate(species))))
    (out / "temperature.json").write_text(json.dumps(temperature, indent=1))
    (out / "config.json").write_text(json.dumps({
        "length": LENGTH, "arch": "cnn-64-128-256", "seed": seed, "epochs": epochs, "epochs_run": epochs_run,
        "n_classes": len(species), "train_time_s": round(train_time, 1), "device": device,
        "test_species_accuracy": test_acc, "best_val_loss": None if best is np.inf else best,
        "tau": tau, "tau_sweep": cal.get("tau_sweep", []), "tau_heldout_species": tau_species,
        "max_sub_rate": max_sub_rate, "aug_calibration": aug_calibration, **rank_taus}, indent=1))
    return out


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--reference-dir", type=Path, required=True)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--epochs", type=int, default=30)
    p.add_argument("--max-sub-rate", type=float, default=MAX_SUB_RATE)
    p.add_argument("--aug-calibration", action="store_true")
    a = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    train(a.reference_dir, a.seed, a.epochs, a.max_sub_rate, a.aug_calibration)


if __name__ == "__main__":
    main()
