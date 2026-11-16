"""Generate 2-D UMAP of low-confidence and unresolved ASVs colored by novelty cluster."""

from __future__ import annotations

import argparse
import logging
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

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

    fig, ax = plt.subplots(figsize=(8, 6))

    clusters = sorted(df["cluster_id"].unique(), key=lambda c: (int(c) if c.lstrip("-").isdigit() else 9999))
    cmap = plt.get_cmap("tab10")

    color_idx = 0
    for cid in clusters:
        sub = df[df["cluster_id"] == cid]
        if cid in ("-1", -1):
            label = "Noise (cluster -1)"
            color = "#aaaaaa"
        else:
            label = f"Cluster {cid}"
            color = cmap(color_idx % 10)
            color_idx += 1

        if has_truth:
            known = sub[~sub["is_novel"]]
            novel = sub[sub["is_novel"]]
            if len(known) > 0:
                ax.scatter(
                    known["x"],
                    known["y"],
                    c=[color],
                    marker="o",
                    s=45,
                    alpha=0.7,
                    edgecolors="none",
                    label=label if len(novel) == 0 else f"{label} (known)",
                )
            if len(novel) > 0:
                ax.scatter(
                    novel["x"],
                    novel["y"],
                    c=[color],
                    marker="*",
                    s=120,
                    alpha=0.9,
                    edgecolors="black",
                    linewidths=0.8,
                    label=f"{label} (novel)" if len(known) > 0 else f"{label} (novel)",
                )
        else:
            ax.scatter(
                sub["x"],
                sub["y"],
                c=[color],
                marker="o",
                s=50,
                alpha=0.8,
                edgecolors="none",
                label=label,
            )

    ax.set_xlabel("UMAP Dimension 1")
    ax.set_ylabel("UMAP Dimension 2")
    title = "2-D UMAP of Uncertain ASV Embeddings"
    if has_truth:
        title += " (Stars = True Novel Taxa)"
    ax.set_title(title)
    ax.legend(bbox_to_anchor=(1.04, 1), loc="upper left", framealpha=0.9)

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
