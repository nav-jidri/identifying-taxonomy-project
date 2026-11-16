"""Common helpers and styles for figure scripts."""

from __future__ import annotations

import logging
from pathlib import Path

import matplotlib
matplotlib.use("Agg")  # Headless backend
import matplotlib.pyplot as plt
import pandas as pd

log = logging.getLogger(__name__)

# Standard styling defaults
plt.rcParams.update({
    "font.size": 11,
    "axes.labelsize": 12,
    "axes.titlesize": 13,
    "xtick.labelsize": 10,
    "ytick.labelsize": 10,
    "legend.fontsize": 10,
    "figure.titlesize": 14,
    "axes.grid": True,
    "grid.alpha": 0.4,
    "grid.linestyle": ":",
})

METHOD_COLORS = {
    "cnn": "#1f77b4",       # blue
    "mmseqs2": "#ff7f0e",   # orange
    "blast": "#2ca02c",     # green
    "truth": "#7f7f7f",     # grey
}

METHOD_LABELS = {
    "cnn": "CNN (calibrated)",
    "mmseqs2": "MMseqs2",
    "blast": "BLASTn",
    "truth": "Ground Truth",
}


def read_tsv(path: Path) -> pd.DataFrame:
    """Read tab-separated values into a DataFrame with string types and no NaN conversion."""
    if not path.is_file():
        raise FileNotFoundError(f"File not found: {path}")
    return pd.read_csv(path, sep="\t", dtype=str, keep_default_na=False)


def save_figure(fig: plt.Figure, out_path: Path, dpi: int = 300) -> Path:
    """Save matplotlib figure to out_path as 300 DPI PNG and close it."""
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, dpi=dpi, bbox_inches="tight")
    plt.close(fig)
    log.info("Saved figure to %s (300 DPI)", out_path)
    return out_path
