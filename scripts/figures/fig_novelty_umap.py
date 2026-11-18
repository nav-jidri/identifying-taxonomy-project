"""Generate 2-D UMAP of low-confidence and unresolved ASVs colored by novelty cluster."""

from __future__ import annotations

import argparse
import logging
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib.lines import Line2D

from scripts.figures._common import read_tsv, save_figure

log = logging.getLogger(__name__)


def plot_novelty_umap(run_dir: Path, out_path: Path) -> Path:
    run_dir = Path(run_dir)
    umap_path = run_dir / "novelty" / "novelty_umap.tsv"
    if not umap_path.is_file():
        umap_path = run_dir / "novelty_umap.tsv"

    if not umap_path.is_file():
        raise FileNotFoundError(
            f"novelty_umap.tsv not found in {run_dir / 'novelty'}. "
            "Note that novelty clustering requires at least 10 low-confidence or unresolved ASVs."
        )

    df = read_tsv(umap_path)
    df["x"] = pd.to_numeric(df["x"], errors="coerce")
    df["y"] = pd.to_numeric(df["y"], errors="coerce")

    # Check for truth information
    truth_path = run_dir / "truth.tsv"
    has_truth = False
    if truth_path.is_file():
        truth_df = read_tsv(truth_path)
        if "in_reference" in truth_df.columns:
            df = df.merge(truth_df[["asv_id", "in_reference"]], on="asv_id", how="left")
            df["is_novel"] = df["in_reference"].str.lower() == "false"
            has_truth = True

    fig, ax = plt.subplots(figsize=(7, 6))
    if not has_truth:
        df["is_novel"] = False
    noise = df["cluster_id"].astype(str) == "-1"
    for novel, color in ((False, "#8c8c8c"), (True, "#d62728")):
        cls = df["is_novel"] == novel
        for is_noise in (False, True):
            sub = df[cls & (noise == is_noise)]
            if len(sub):
                ax.scatter(sub["x"], sub["y"], s=45, marker="o", alpha=0.85, linewidths=1.2,
                           facecolors="none" if is_noise else color, edgecolors=color)

    handles = [Line2D([], [], marker="o", linestyle="", color="#8c8c8c", label="Known")]
    if has_truth:
        handles.append(Line2D([], [], marker="o", linestyle="", color="#d62728", label="Novel"))
    handles.append(Line2D([], [], marker="o", linestyle="", markerfacecolor="none", markeredgecolor="black", label="Noise (hollow)"))
    ax.set_xlabel("UMAP Dimension 1")
    ax.set_ylabel("UMAP Dimension 2")
    ax.set_title("2-D UMAP of Uncertain ASV Embeddings")
    ax.legend(handles=handles, loc="best", framealpha=0.9)

    return save_figure(fig, out_path)


def main(argv: list[str] | None = None) -> Path:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--run-dir", type=Path, required=True, help="Run output directory")
    p.add_argument("--out-dir", type=Path, default=None, help="Output directory for PNG")
    args = p.parse_args(argv)

    out_dir = args.out_dir if args.out_dir is not None else args.run_dir
    out_path = out_dir / "fig_novelty_umap.png"
    return plot_novelty_umap(args.run_dir, out_path)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    main()
