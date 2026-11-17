"""Generate reference-completeness experiment figures (accuracy and Shannon error vs R)."""

from __future__ import annotations

import argparse
import logging
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from scripts.figures._common import METHOD_COLORS, METHOD_LABELS, read_tsv, save_figure

log = logging.getLogger(__name__)


def plot_completeness(results_path: Path, out_path: Path) -> Path:
    results_path = Path(results_path)
    if not results_path.is_file():
        raise FileNotFoundError(f"Completeness results file not found: {results_path}")

    df = read_tsv(results_path)
    for col in ["R", "fraction", "rep", "accuracy", "f1", "ece", "richness_abs_err", "shannon_abs_err", "simpson_abs_err"]:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")

    # Panel 1: accuracy on the constant evaluation set (subset 'all'), species and genus
    acc_sub = df[(df["rank"].isin(["species", "genus"])) & (df["subset"] == "all")].copy()

    # Panel 2: Shannon Error (diversity rows where mode in {'hard', 'soft'})
    div_sub = df[df["mode"].isin(["hard", "soft"])].copy()

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12, 5))

    # --- Plot Panel 1: accuracy vs R (solid = species, dashed = genus) ---
    methods = sorted(acc_sub["method"].unique(), key=lambda m: (m != "cnn", m != "mmseqs2", m))
    for m in methods:
        for rank, ls, marker in (("species", "-", "o"), ("genus", "--", "s")):
            m_df = acc_sub[(acc_sub["method"] == m) & (acc_sub["rank"] == rank)]
            if m_df.empty:
                continue
            grouped = m_df.groupby("R")["accuracy"].agg(["mean", "std"]).reset_index()
            grouped["std"] = grouped["std"].fillna(0.0)
            ax1.errorbar(
                grouped["R"], grouped["mean"], yerr=grouped["std"],
                label=f"{METHOD_LABELS.get(m, m)} ({rank})", color=METHOD_COLORS.get(m, None),
                marker=marker, linestyle=ls, capsize=4, linewidth=1.8, markersize=6,
            )

    ax1.set_xlabel("Reference Completeness $R$")
    ax1.set_ylabel("Accuracy (all mock ASVs)")
    ax1.set_title("Accuracy (solid: species, dashed: genus)")
    ax1.set_ylim(-0.05, 1.05)
    ax1.legend(loc="lower right", framealpha=0.9, fontsize=8)

    # --- Plot Panel 2: Shannon Error vs R ---
    # CNN hard, CNN soft, baselines hard
    series_configs = [
        ("cnn", "hard", "CNN (hard)", "#1f77b4", "o", "-"),
        ("cnn", "soft", "CNN (soft)", "#17becf", "s", "--"),
        ("mmseqs2", "hard", "MMseqs2 (hard)", "#ff7f0e", "^", "-"),
        ("blast", "hard", "BLASTn (hard)", "#2ca02c", "D", "-"),
    ]

    for m, mode, label, color, marker, ls in series_configs:
        s_df = div_sub[(div_sub["method"] == m) & (div_sub["mode"] == mode)]
        if s_df.empty:
            continue
        grouped = s_df.groupby("R")["shannon_abs_err"].agg(["mean", "std"]).reset_index()
        grouped["std"] = grouped["std"].fillna(0.0)

        ax2.errorbar(
            grouped["R"],
            grouped["mean"],
            yerr=grouped["std"],
            label=label,
            color=color,
            marker=marker,
            linestyle=ls,
            capsize=4,
            linewidth=1.8,
            markersize=6,
        )

    ax2.set_xlabel("Reference Completeness $R$")
    ax2.set_ylabel("Shannon Index Absolute Error $|H'_{est} - H'_{true}|$")
    ax2.set_title("Shannon Error vs. Completeness")
    ax2.legend(loc="upper right", framealpha=0.9)

    fig.suptitle("Reference-Completeness Experiments Degradation", fontsize=13, y=1.02)
    return save_figure(fig, out_path)


def main(argv: list[str] | None = None) -> Path:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--results", type=Path, required=True, help="Path to completeness results.tsv")
    p.add_argument("--out-dir", type=Path, default=None, help="Output directory for PNG")
    args = p.parse_args(argv)

    out_dir = args.out_dir if args.out_dir is not None else args.results.parent
    out_path = out_dir / "fig_completeness.png"
    return plot_completeness(args.results, out_path)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    main()
