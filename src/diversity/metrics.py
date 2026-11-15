"""Diversity metrics for the eDNA biodiversity pipeline.

This module provides pure functions for computing alpha-diversity metrics
(richness, Shannon entropy, Simpson diversity) and a main orchestration
function ``compute_diversity`` that reads an ASV abundance table together
with taxonomic predictions and writes a tidy TSV of per-sample diversity
statistics.

eDNA caveat
-----------
eDNA read counts are only a rough proxy for abundance (PCR bias,
differential amplification efficiency, and sequencing depth all distort
true community composition). Diversity values derived here should be
treated as relative estimates only.

Operational notes
-----------------
* Hard mode is computed for every (sample, method) pair present in the
  predictions file. Pairs that have no "assigned" species-level
  predictions still appear in the output with richness=0, shannon=0.0,
  simpson=0.0.
* Soft mode (probabilistic) rows are only written when ``probabilities``
  is not None, and only for method ``"cnn"``. If ``probabilities`` is
  provided but ``"cnn"`` is absent from the predictions file, a
  ``ValueError`` is raised.
* ``richness(counts)`` counts entries with count > 0 (hard mode, integer).
* Soft-mode richness is the *expected* number of species present,
  sum_j [1 - prod_i (1 - P(j | x_i))] over the ASVs i of the sample (assuming
  ASVs are independent). It is a float, does not depend on read depth, and cannot
  exceed the number of ASVs. Soft Shannon and Simpson use E[n_j] = sum_i count_i * P(j | x_i).
"""

from __future__ import annotations

import argparse
import logging
import math
from pathlib import Path
from typing import Sequence

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Allowed values (mirrors AI_CONTEXT.md §5 / src/contracts.py)
# ---------------------------------------------------------------------------
_ALLOWED_METHODS: frozenset[str] = frozenset({"cnn", "mmseqs2", "blast", "truth"})
_ALLOWED_MODES: frozenset[str] = frozenset({"hard", "soft"})
_ALLOWED_RANKS: frozenset[str] = frozenset(
    {"species", "genus", "family", "order", "class", "phylum", "unresolved"}
)
_ALLOWED_STATUSES: frozenset[str] = frozenset({"assigned", "low_confidence", "unresolved"})

# Output column order
_OUTPUT_COLS: list[str] = ["sample_id", "method", "mode", "richness", "shannon", "simpson"]

# Required input columns
_ASV_COLS: frozenset[str] = frozenset({"asv_id", "sample_id", "read_count"})
_PRED_COLS: frozenset[str] = frozenset(
    {"asv_id", "method", "predicted_taxon", "rank", "confidence", "status", "cluster_id"}
)
_PROB_COLS: frozenset[str] = frozenset({"asv_id", "taxon", "prob"})


# ---------------------------------------------------------------------------
# Pure metric functions
# ---------------------------------------------------------------------------

def richness(counts: Sequence[float], min_count: float = 0.0) -> int:
    """Return the number of entries meeting the minimum count threshold.

    Returns 0 for an empty sequence or when no entry meets the threshold.

    Parameters
    ----------
    counts:
        Non-negative counts or expected counts (floats allowed).
    min_count:
        Threshold. Default 0.0 counts entries with count > 0.0 (hard mode).
        When min_count > 0.0 (e.g. min_count=1.0 for soft mode), counts entries
        with count >= min_count.
    """
    if min_count > 0.0:
        return sum(1 for c in counts if c >= min_count)
    return sum(1 for c in counts if c > 0.0)


def shannon(counts: Sequence[float]) -> float:
    """Return Shannon entropy H' = -∑ p ln p (natural logarithm).

    0 ln 0 is defined as 0. Returns 0.0 for empty input or total == 0.
    Never returns NaN or -0.0.

    Parameters
    ----------
    counts:
        Non-negative counts or expected counts.
    """
    total = sum(counts)
    if total == 0.0:
        return 0.0
    result = 0.0
    for c in counts:
        if c > 0:
            p = c / total
            result -= p * math.log(p)
    return 0.0 if result <= 0.0 else result


def simpson(counts: Sequence[float]) -> float:
    """Return Simpson diversity D = 1 - ∑ p².

    Returns 0.0 for empty input or total == 0. Never returns NaN or -0.0.

    Parameters
    ----------
    counts:
        Non-negative counts or expected counts.
    """
    total = sum(counts)
    if total == 0.0:
        return 0.0
    val = 1.0 - sum((c / total) ** 2 for c in counts if c > 0)
    return 0.0 if val <= 0.0 else val


# ---------------------------------------------------------------------------
# I/O helpers
# ---------------------------------------------------------------------------

def _read_asv_table(path: Path) -> pd.DataFrame:
    """Read and validate the ASV abundance table."""
    df = pd.read_csv(path, sep="\t", dtype=str, keep_default_na=False)
    missing = _ASV_COLS - set(df.columns)
    if missing:
        raise ValueError(f"asv_table is missing required columns: {sorted(missing)}")
    # Convert read_count to int
    try:
        df["read_count"] = df["read_count"].astype(int)
    except (ValueError, TypeError) as exc:
        raise ValueError(f"asv_table 'read_count' column contains non-integer values: {exc}") from exc
    if (df["read_count"] < 0).any():
        raise ValueError("asv_table 'read_count' column contains negative values")
    return df


def _read_predictions(path: Path) -> pd.DataFrame:
    """Read and validate the predictions file, logging unknown values."""
    df = pd.read_csv(path, sep="\t", dtype=str, keep_default_na=False)
    missing = _PRED_COLS - set(df.columns)
    if missing:
        raise ValueError(f"predictions is missing required columns: {sorted(missing)}")

    # Warn on unknown categorical values (do not crash)
    unknown_methods = set(df["method"].unique()) - _ALLOWED_METHODS
    if unknown_methods:
        logger.warning("predictions contains unknown method value(s): %s", sorted(unknown_methods))

    unknown_ranks = set(df["rank"].unique()) - _ALLOWED_RANKS
    if unknown_ranks:
        logger.warning("predictions contains unknown rank value(s): %s", sorted(unknown_ranks))

    unknown_statuses = set(df["status"].unique()) - _ALLOWED_STATUSES
    if unknown_statuses:
        logger.warning("predictions contains unknown status value(s): %s", sorted(unknown_statuses))

    # Convert confidence to float
    try:
        df["confidence"] = df["confidence"].astype(float)
    except (ValueError, TypeError) as exc:
        raise ValueError(f"predictions 'confidence' column contains non-numeric values: {exc}") from exc
    return df


# ---------------------------------------------------------------------------
# Hard-mode diversity
# ---------------------------------------------------------------------------

def _compute_hard(
    asv_df: pd.DataFrame,
    pred_df: pd.DataFrame,
) -> list[dict]:
    """Compute hard-mode diversity rows for every (sample, method) pair."""
    all_samples = sorted(asv_df["sample_id"].unique())
    all_methods = sorted(pred_df["method"].unique())

    # Filter to species-level assigned predictions with a non-empty taxon
    assigned = pred_df[
        (pred_df["status"] == "assigned")
        & (pred_df["rank"] == "species")
        & (pred_df["predicted_taxon"] != "")
    ]

    rows: list[dict] = []

    if assigned.empty:
        for sample in all_samples:
            for method in all_methods:
                rows.append(
                    {
                        "sample_id": sample,
                        "method": method,
                        "mode": "hard",
                        "richness": 0,
                        "shannon": 0.0,
                        "simpson": 0.0,
                    }
                )
        return rows

    # Merge predictions with ASV table to get read counts
    merged = assigned.merge(
        asv_df[["asv_id", "sample_id", "read_count"]],
        on="asv_id",
        how="inner",
    )

    # Group by (sample_id, method, predicted_taxon) to aggregate read counts
    grouped = (
        merged.groupby(["sample_id", "method", "predicted_taxon"], sort=False)["read_count"]
        .sum()
        .reset_index()
    )

    for sample in all_samples:
        for method in all_methods:
            sub = grouped[(grouped["sample_id"] == sample) & (grouped["method"] == method)]
            if sub.empty:
                rows.append(
                    {
                        "sample_id": sample,
                        "method": method,
                        "mode": "hard",
                        "richness": 0,
                        "shannon": 0.0,
                        "simpson": 0.0,
                    }
                )
            else:
                counts = sub["read_count"].tolist()
                rows.append(
                    {
                        "sample_id": sample,
                        "method": method,
                        "mode": "hard",
                        "richness": richness(counts),
                        "shannon": shannon(counts),
                        "simpson": simpson(counts),
                    }
                )

    return rows


# ---------------------------------------------------------------------------
# Soft-mode diversity (CNN only)
# ---------------------------------------------------------------------------

def _compute_soft(
    asv_df: pd.DataFrame,
    pred_df: pd.DataFrame,
    prob_path: Path,
) -> list[dict]:
    """Compute soft-mode diversity rows using CNN probability distributions.

    Parameters
    ----------
    asv_df:
        ASV abundance table (asv_id, sample_id, read_count).
    pred_df:
        Predictions file (used only to verify "cnn" is present).
    prob_path:
        Path to a parquet file with columns ``asv_id``, ``taxon``, ``prob``.

    Raises
    ------
    ValueError
        If ``"cnn"`` is not among the methods in *pred_df*, or if required
        columns are missing from *prob_path*.
    """
    all_methods = set(pred_df["method"].unique())
    if "cnn" not in all_methods:
        raise ValueError(
            "probabilities file was provided but method 'cnn' is absent from the "
            "predictions file; cannot compute soft-mode diversity."
        )

    all_samples = sorted(asv_df["sample_id"].unique())

    # Read probability table: asv_id, taxon, prob
    prob_df = pd.read_parquet(prob_path)
    missing_cols = _PROB_COLS - set(prob_df.columns)
    if missing_cols:
        raise ValueError(f"probabilities parquet is missing required columns: {sorted(missing_cols)}")

    # Warn on missing ASVs and skip them
    asv_ids_in_asv_table = set(asv_df["asv_id"])
    asv_ids_in_prob = set(prob_df["asv_id"])
    missing_asvs = asv_ids_in_asv_table - asv_ids_in_prob
    if missing_asvs:
        logger.warning(
            "ASVs present in asv_table but missing from probabilities file: %s; skipping them.",
            sorted(missing_asvs),
        )

    prob_subset = prob_df[["asv_id", "taxon", "prob"]].copy()
    prob_subset["prob"] = prob_subset["prob"].astype(float)

    merged = asv_df.loc[asv_df["read_count"] > 0, ["asv_id", "sample_id", "read_count"]].merge(
        prob_subset,
        on="asv_id",
        how="inner",
    )
    merged["expected"] = merged["read_count"] * merged["prob"]
    # log P(taxon absent from ASV i) = log1p(-P); p = 1 gives -inf, i.e. present with certainty
    with np.errstate(divide="ignore"):
        merged["log_absent"] = np.log1p(-merged["prob"].clip(upper=1.0))

    expected_df = (
        merged.groupby(["sample_id", "taxon"], sort=False)
        .agg(expected=("expected", "sum"), log_absent=("log_absent", "sum"))
        .reset_index()
    )
    # probability that at least one ASV of the sample belongs to the taxon
    expected_df["present"] = 1.0 - np.exp(expected_df["log_absent"])

    rows: list[dict] = []
    samples_with_data = set(expected_df["sample_id"].unique()) if not expected_df.empty else set()

    for sample in all_samples:
        if sample not in samples_with_data:
            rows.append(
                {
                    "sample_id": sample,
                    "method": "cnn",
                    "mode": "soft",
                    "richness": 0,
                    "shannon": 0.0,
                    "simpson": 0.0,
                }
            )
        else:
            sub = expected_df[expected_df["sample_id"] == sample]
            exp_counts = sub["expected"].tolist()
            rows.append(
                {
                    "sample_id": sample,
                    "method": "cnn",
                    "mode": "soft",
                    "richness": float(sub["present"].sum()),
                    "shannon": shannon(exp_counts),
                    "simpson": simpson(exp_counts),
                }
            )

    return rows


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def compute_diversity(
    asv_table: Path,
    predictions: Path,
    out_path: Path,
    probabilities: Path | None = None,
) -> Path:
    """Compute alpha-diversity metrics and write a tidy TSV.

    Parameters
    ----------
    asv_table:
        TSV with columns ``asv_id``, ``sample_id``, ``read_count``.
    predictions:
        TSV with columns ``asv_id``, ``method``, ``predicted_taxon``,
        ``rank``, ``confidence``, ``status``, ``cluster_id``.
    out_path:
        Destination path for the output TSV (parent directory must exist).
    probabilities:
        Optional parquet file with columns ``asv_id``, ``taxon``, ``prob``.
        When provided, soft-mode rows are appended for method ``"cnn"``.

    Returns
    -------
    Path
        The resolved path of the written output file.

    Raises
    ------
    ValueError
        On missing required columns, negative read counts, or when
        *probabilities* is provided but ``"cnn"`` is absent from *predictions*.
    """
    asv_df = _read_asv_table(asv_table)
    pred_df = _read_predictions(predictions)

    all_rows: list[dict] = []

    # Hard mode — all methods
    all_rows.extend(_compute_hard(asv_df, pred_df))

    # Soft mode — CNN only, only when probabilities provided
    if probabilities is not None:
        all_rows.extend(_compute_soft(asv_df, pred_df, probabilities))

    out_df = pd.DataFrame(all_rows, columns=_OUTPUT_COLS)

    if not out_df.empty:
        # Sort: sample_id asc, method asc, mode (hard before soft)
        mode_order = pd.CategoricalDtype(categories=["hard", "soft"], ordered=True)
        out_df["mode"] = out_df["mode"].astype(mode_order)
        out_df = out_df.sort_values(["sample_id", "method", "mode"]).reset_index(drop=True)
        out_df["mode"] = out_df["mode"].astype(str)
        # hard richness stays an integer, soft richness is a float (object dtype keeps both as written)
        out_df["richness"] = pd.Series([int(r) if m == "hard" else float(r) for r, m in zip(out_df["richness"], out_df["mode"])],
                                       index=out_df.index, dtype=object)
        out_df["shannon"] = out_df["shannon"].astype(float)
        out_df["simpson"] = out_df["simpson"].astype(float)

    out_path = Path(out_path)
    out_df.to_csv(out_path, sep="\t", index=False, lineterminator="\n")
    logger.info("Diversity metrics written to %s (%d rows)", out_path, len(out_df))
    return out_path


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    parser = argparse.ArgumentParser(description="Compute alpha-diversity metrics.")
    parser.add_argument("--asv-table", type=Path, required=True, help="ASV abundance table (TSV)")
    parser.add_argument("--predictions", type=Path, required=True, help="Taxonomic predictions (TSV)")
    parser.add_argument("--out", type=Path, required=True, help="Output diversity TSV")
    parser.add_argument(
        "--probabilities",
        type=Path,
        default=None,
        help="CNN probability table (parquet); enables soft mode",
    )
    args = parser.parse_args()
    compute_diversity(args.asv_table, args.predictions, args.out, args.probabilities)
