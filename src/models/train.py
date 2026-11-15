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

from src.models.augment import augment
from src.models.cnn import CNN
from src.models.encoding import PAD, to_index
from src.utils.device import get_device, set_seed

log = logging.getLogger(__name__)
LENGTH, COPIES, BATCH, PATIENCE = 220, 20, 256, 5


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


def train(reference_dir: Path, seed: int = 0, epochs: int = 30) -> Path:
    """Trains on split==train, calibrates on split==val (T13), writes reference_dir/model/. Returns that dir."""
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
        reads = [augment(s, rng) for s in tr["seq"] for _ in range(COPIES)]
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

    out = reference_dir / "model"
    out.mkdir(exist_ok=True)
    torch.save({k: v.cpu() for k, v in model.state_dict().items()}, out / "model.pt")
    (out / "labels.json").write_text(json.dumps(dict(enumerate(species))))
    (out / "temperature.json").write_text(json.dumps({"T": 1.0}))  # T13 fits the real value
    (out / "config.json").write_text(json.dumps({
        "length": LENGTH, "arch": "cnn-64-128-256", "seed": seed, "epochs": epochs, "epochs_run": epochs_run,
        "n_classes": len(species), "train_time_s": round(train_time, 1), "device": device,
        "test_species_accuracy": test_acc, "best_val_loss": None if best is np.inf else best}, indent=1))
    return out


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--reference-dir", type=Path, required=True)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--epochs", type=int, default=30)
    a = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    train(a.reference_dir, a.seed, a.epochs)


if __name__ == "__main__":
    main()
