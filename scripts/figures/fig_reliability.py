"""Generate CNN reliability diagram (15 bins) on validation split before and after temperature scaling."""

from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import torch

from scripts.figures._common import save_figure
from src.models.calibrate import _conf_correct, ece
from src.models.cnn import CNN
from src.models.train import _encode, get_logits, load_reference

log = logging.getLogger(__name__)


def _get_val_logits_and_labels(reference_dir: Path) -> tuple[torch.Tensor, torch.Tensor]:
    """Look for saved validation logits/probabilities; if none exist, compute them on CPU."""
    model_dir = reference_dir / "model"
    # Check for pre-saved logits
    for candidate in ["val_logits.pt", "validation_logits.pt"]:
        p = model_dir / candidate
        if p.is_file():
            log.info("Loading pre-saved validation logits from %s", p)
            saved = torch.load(p, map_location="cpu")
            return saved["logits"], saved["labels"]

    log.info("No saved validation logits found; computing logits on validation split using CPU...")
    df = load_reference(reference_dir)
    species = sorted(df.loc[df["split"] == "train", "species"].unique())
    cls = {s: i for i, s in enumerate(species)}

    va = df[df["split"] == "val"]
    va = va[va["species"].isin(cls)]
    if len(va) == 0:
        raise ValueError(f"No validation sequences found matching training species in {reference_dir}")

    val_idx = _encode(va["seq"].tolist())
    val_y = torch.tensor([cls[s] for s in va["species"]])

    model = CNN(len(species))
    model.load_state_dict(torch.load(model_dir / "model.pt", map_location="cpu"))
    model.eval()

    val_logits = get_logits(model, val_idx, "cpu")
    return val_logits, val_y


def _compute_diagram_bins(conf: np.ndarray, correct: np.ndarray, n_bins: int = 15):
    bins = np.minimum((conf * n_bins).astype(int), n_bins - 1)
    bin_confs, bin_accs, bin_counts = [], [], []
    for b in range(n_bins):
        m = bins == b
        if m.any():
            bin_confs.append(float(conf[m].mean()))
            bin_accs.append(float(correct[m].mean()))
            bin_counts.append(int(m.sum()))
        else:
            bin_confs.append(float((b + 0.5) / n_bins))
            bin_accs.append(0.0)
            bin_counts.append(0)
    return np.array(bin_confs), np.array(bin_accs), np.array(bin_counts)


def plot_reliability(reference_dir: Path, out_path: Path) -> Path:
    reference_dir = Path(reference_dir)
    model_dir = reference_dir / "model"
    if not model_dir.is_dir():
        raise FileNotFoundError(f"Model directory not found at {model_dir}")

    temp_path = model_dir / "temperature.json"
    if not temp_path.is_file():
        raise FileNotFoundError(f"temperature.json not found at {temp_path}")

    temp_info = json.loads(temp_path.read_text())
    t_val = float(temp_info.get("T", 1.0))

    logits, labels = _get_val_logits_and_labels(reference_dir)

    # Before scaling (T = 1.0)
    conf_before, ok_before = _conf_correct(logits, labels, 1.0)
    ece_before = ece(conf_before, ok_before, n_bins=15)
    b_confs_before, b_accs_before, b_counts_before = _compute_diagram_bins(conf_before, ok_before, 15)

    # After scaling (T = t_val)
    conf_after, ok_after = _conf_correct(logits, labels, t_val)
    ece_after = ece(conf_after, ok_after, n_bins=15)
    b_confs_after, b_accs_after, b_counts_after = _compute_diagram_bins(conf_after, ok_after, 15)

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11, 5), sharey=True)
    bin_centers = np.linspace(1 / 30, 29 / 30, 15)
    width = 1 / 15

    # Panel 1: Uncalibrated
    ax1.plot([0, 1], [0, 1], "k--", alpha=0.7, label="Ideal")
    ax1.bar(
        bin_centers,
        b_accs_before,
        width=width * 0.9,
        alpha=0.6,
        color="#1f77b4",
        edgecolor="black",
        label=f"Outputs (ECE = {ece_before:.4f})",
    )
    ax1.set_xlim(0, 1)
    ax1.set_ylim(0, 1.05)
    ax1.set_xlabel("Confidence")
    ax1.set_ylabel("Accuracy")
    ax1.set_title("Uncalibrated (T = 1.000)")
    ax1.legend(loc="upper left")

    # Panel 2: Calibrated
    ax2.plot([0, 1], [0, 1], "k--", alpha=0.7, label="Ideal")
    ax2.bar(
        bin_centers,
        b_accs_after,
        width=width * 0.9,
        alpha=0.6,
        color="#2ca02c",
        edgecolor="black",
        label=f"Outputs (ECE = {ece_after:.4f})",
    )
    ax2.set_xlim(0, 1)
    ax2.set_xlabel("Confidence")
    ax2.set_title(f"Calibrated (T = {t_val:.3f})")
    ax2.legend(loc="upper left")

    fig.suptitle("Reliability Diagram (Validation Split, 15 bins)", fontsize=13, y=1.02)
    return save_figure(fig, out_path)


def main(argv: list[str] | None = None) -> Path:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--reference-dir", type=Path, required=True, help="Reference directory")
    p.add_argument("--out-dir", type=Path, default=None, help="Output directory for PNG")
    args = p.parse_args(argv)

    out_dir = args.out_dir if args.out_dir is not None else args.reference_dir
    out_path = out_dir / "fig_reliability.png"
    return plot_reliability(args.reference_dir, out_path)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    main()
