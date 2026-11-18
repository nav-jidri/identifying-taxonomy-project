"""Generate grouped bar chart of classification accuracy by taxonomic rank (known and novel ASVs)."""

from __future__ import annotations

import argparse
import logging
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from scripts.figures._common import METHOD_COLORS, METHOD_LABELS, read_tsv, save_figure

log = logging.getLogger(__name__)
RANKS = ["species", "genus", "family"]


def _panel(ax, df: pd.DataFrame, subset: str, title: str) -> None:
    sub = df[(df["subset"] == subset) & (df["rank"].isin(RANKS))].copy()
    sub["accuracy"] = pd.to_numeric(sub["accuracy"], errors="coerce")
    sub["n"] = pd.to_numeric(sub["n"], errors="coerce").fillna(0).astype(int)
    methods = sorted(sub["method"].unique(), key=lambda m: (m != "cnn", m != "mmseqs2", m))
    x = np.arange(len(RANKS))
    bar_width = 0.8 / max(len(methods), 1)
    for i, m in enumerate(methods):
        accs = sub[sub["method"] == m].set_index("rank").reindex(RANKS)["accuracy"].to_numpy()
        ax.bar(x - 0.4 + (i + 0.5) * bar_width, accs, width=bar_width, label=METHOD_LABELS.get(m, m),
               color=METHOD_COLORS.get(m, None), edgecolor="black", linewidth=0.8)
    n = int(sub["n"].max()) if len(sub) else 0
    ax.set_xticks(x)
    ax.set_xticklabels([r.capitalize() for r in RANKS])
    ax.set_xlabel("Taxonomic Rank")
    ax.set_ylim(0, 1.05)
    ax.set_title(f"{title} (n={n})")


def plot_accuracy_by_rank(run_dir: Path, out_path: Path) -> Path:
    metrics_path = run_dir / "metrics.tsv"
    if not metrics_path.is_file():
        raise FileNotFoundError(
            f"Metrics file not found: {metrics_path}. "
            "Ensure the pipeline was run with --truth."
        )

    df = read_tsv(metrics_path)
    if df[(df["subset"] == "known") & (df["rank"].isin(RANKS))].empty:
        raise ValueError(f"No 'known' subset rows found in {metrics_path}")

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11, 5), sharey=True)
    _panel(ax1, df, "known", "Known species")
    _panel(ax2, df, "novel", "Novel species")
    ax1.set_ylabel("Accuracy")
    ax1.legend(loc="upper right", framealpha=0.9)
    fig.suptitle("Classification Accuracy by Taxonomic Rank", fontsize=13)
    return save_figure(fig, out_path)


def main(argv: list[str] | None = None) -> Path:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--run-dir", type=Path, required=True, help="Run output directory")
    p.add_argument("--out-dir", type=Path, default=None, help="Output directory for PNG")
    args = p.parse_args(argv)

    out_dir = args.out_dir if args.out_dir is not None else args.run_dir
    out_path = out_dir / "fig_accuracy_by_rank.png"
    return plot_accuracy_by_rank(args.run_dir, out_path)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    main()
