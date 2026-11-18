"""Recompute tau from a saved model (no retraining) and rewrite config.json tau / tau_sweep."""

import argparse
import json
import logging
from pathlib import Path

import numpy as np
import torch

import pandas as pd

from src.models.calibrate import choose_tau, tune_rank_taus
from src.models.cnn import CNN
from src.models.train import _encode, get_logits, load_reference
from src.utils.device import get_device

log = logging.getLogger(__name__)


def retune_tau(reference_dir: Path) -> float:
    """Reload model + val + the tuning half of held-out species (config.json), choose tau, tau_genus and
    tau_family, rewrite config. Returns the species tau."""
    model_dir = Path(reference_dir) / "model"
    cfg = json.loads((model_dir / "config.json").read_text())
    labels = json.loads((model_dir / "labels.json").read_text())
    species = [labels[str(i)] for i in range(len(labels))]
    cls = {s: i for i, s in enumerate(species)}
    temp = json.loads((model_dir / "temperature.json").read_text())["T"]

    device = get_device()
    model = CNN(len(species)).to(device)
    model.load_state_dict(torch.load(model_dir / "model.pt", map_location=device))

    df = load_reference(Path(reference_dir))
    va = df[(df["split"] == "val") & df["species"].isin(cls)]
    held = df[(df["split"] == "heldout") & df["species"].isin(cfg["tau_heldout_species"])]

    def conf_pred(seqs: list[str]) -> tuple[np.ndarray, np.ndarray]:
        p = torch.softmax(get_logits(model, _encode(seqs), device).double() / temp, dim=1).max(dim=1)
        return p.values.numpy(), p.indices.numpy()

    val_conf, val_pred = conf_pred(va["seq"].tolist())
    held_conf, _ = conf_pred(held["seq"].tolist())
    tau, sweep = choose_tau(val_conf, val_pred == va["species"].map(cls).to_numpy(), held_conf)
    tg, tf, sweeps = tune_rank_taus(get_logits(model, _encode(va["seq"].tolist()), device), va["species"].tolist(),
                                    get_logits(model, _encode(held["seq"].tolist()), device) if len(held) else None,
                                    held["species"].tolist(), temp, species, df, tau)
    cfg.update(tau=tau, tau_sweep=sweep, tau_genus=tg, tau_family=tf, **sweeps)
    (model_dir / "config.json").write_text(json.dumps(cfg, indent=1))
    log.info("tau = %.2f, tau_genus = %.2f, tau_family = %.2f (val %d, held-out tuning sequences %d)", tau, tg, tf, len(va), len(held))
    return tau


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--reference-dir", type=Path, required=True)
    a = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    retune_tau(a.reference_dir)


if __name__ == "__main__":
    main()
