"""Generate estimated vs true Shannon diversity per sample (scatter with y = x line)."""

from __future__ import annotations

import argparse
import logging
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from scripts.figures._common import METHOD_COLORS, METHOD_LABELS, read_tsv, save_figure

log = logging.getLogger(__name__)

STYLE_MAP = {
    ("cnn", "hard"): {"marker": "o", "color": METHOD_COLORS.get("cnn", "#1f77b4"), "label": "CNN (hard)"},
    ("cnn", "soft"): {"marker": "s", "color": "#17becf", "label": "CNN (soft, probabilistic)"},
    ("mmseqs2", "hard"): {"marker": "^", "color": METHOD_COLORS.get("mmseqs2", "#ff7f0e"), "label": "MMseqs2 (hard)"},
    ("blast", "hard"): {"marker": "D", "color": METHOD_COLORS.get("blast", "#2ca02c"), "label": "BLASTn (hard)"},
}


def plot_diversity_hard_soft(run_dir: Path, out_path: Path) -> Path:
    run_dir = Path(run_dir)
    div_path = run_dir / "diversity.tsv"
    truth_path = run_dir / "diversity_truth.tsv"

    if not div_path.is_file():
        raise FileNotFoundError(f"diversity.tsv not found in {run_dir}")
    if not truth_path.is_file():
        raise FileNotFoundError(
            f"diversity_truth.tsv not found in {run_dir}. "
            "Ensure the pipeline was run with a mock community that has ground truth diversity."
        )

    div_df = read_tsv(div_path)
    truth_df = read_tsv(truth_path)

    div_df["shannon"] = pd.to_numeric(div_df["shannon"], errors="coerce")
    truth_df["shannon"] = pd.to_numeric(truth_df["shannon"], errors="coerce")

    merged = div_df.merge(truth_df[["sample_id", "shannon"]], on="sample_id", suffixes=("", "_truth"))
    if merged.empty:
        raise ValueError(f"No matching samples found between {div_path} and {truth_path}")

    fig, ax = plt.subplots(figsize=(7, 6))

    # Diagonal y = x line
    all_vals = np.concatenate([merged["shannon"].dropna(), merged["shannon_truth"].dropna()])
    min_val = max(0.0, float(all_vals.min()) - 0.2) if len(all_vals) else 0.0
    max_val = float(all_vals.max()) + 0.3 if len(all_vals) else 3.0
    ax.plot([min_val, max_val], [min_val, max_val], "k--", alpha=0.6, label="Ideal (y = x)")

    pairs = merged.groupby(["method", "mode"]).size().index
    for method, mode in pairs:
        sub = merged[(merged["method"] == method) & (merged["mode"] == mode)]
        style = STYLE_MAP.get(
            (method, mode),
            {"marker": "o", "color": None, "label": f"{METHOD_LABELS.get(method, method)} ({mode})"},
        )
        ax.scatter(
            sub["shannon_truth"],
            sub["shannon"],
            marker=style["marker"],
            color=style["color"],
            s=70,
            alpha=0.85,
            edgecolors="black",
            linewidths=0.7,
            label=style["label"],
        )

    ax.set_xlim(min_val, max_val)
    ax.set_ylim(min_val, max_val)
    ax.set_xlabel("True Shannon Index H' (mock community)")
    ax.set_ylabel("Estimated Shannon Index H'")
    ax.set_title("Estimated vs. True Shannon Diversity per Sample")
    ax.legend(loc="upper left", framealpha=0.9)

    # Subtitle / caveat about read counts
    fig.text(
        0.5,
        -0.02,
        "Note: eDNA read counts are only a rough proxy for abundance (PCR bias).",
        ha="center",
        fontsize=9,
        style="italic",
        color="#555555",
    )

    return save_figure(fig, out_path)


def main(argv: list[str] | None = None) -> Path:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--run-dir", type=Path, required=True, help="Run output directory")
    p.add_argument("--out-dir", type=Path, default=None, help="Output directory for PNG")
    args = p.parse_args(argv)

    out_dir = args.out_dir if args.out_dir is not None else args.run_dir
    out_path = out_dir / "fig_diversity_hard_soft.png"
    return plot_diversity_hard_soft(args.run_dir, out_path)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    main()
