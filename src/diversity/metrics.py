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
* Soft mode is the expected diversity under the model's own uncertainty. Richness is the analytic
  expected number of species present, sum_j [1 - prod_i (1 - P(j | x_i))] over the ASVs i of the sample
  (assuming independent ASVs): a float that does not depend on read depth. Shannon and Simpson are the mean
  over ``n_draws`` seeded Monte Carlo draws in which every ASV is assigned wholly to one species sampled from
  P(j | x_i). (Shannon/Simpson of the expected counts E[n_j] overestimate diversity; see
  ``expected_count_diversity``, kept for comparison only.)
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
_ALLOWED_METHODS: frozenset[str] = frozenset({"cnn", "cnn_verified", "mmseqs2", "blast", "truth"})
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

def _soft_inputs(asv_df: pd.DataFrame, pred_df: pd.DataFrame | None, prob_path: Path) -> pd.DataFrame:
    """Validate and merge the ASV table with the CNN probabilities: asv_id, sample_id, read_count, taxon, prob.

    Raises ValueError if "cnn" is absent from *pred_df* (when given) or required columns are missing.
    """
    if pred_df is not None and "cnn" not in set(pred_df["method"].unique()):
        raise ValueError(
            "probabilities file was provided but method 'cnn' is absent from the "
            "predictions file; cannot compute soft-mode diversity."
        )
    prob_df = pd.read_parquet(prob_path)
    missing_cols = _PROB_COLS - set(prob_df.columns)
    if missing_cols:
        raise ValueError(f"probabilities parquet is missing required columns: {sorted(missing_cols)}")
    missing_asvs = set(asv_df["asv_id"]) - set(prob_df["asv_id"])
    if missing_asvs:
        logger.warning(
            "ASVs present in asv_table but missing from probabilities file: %s; skipping them.",
            sorted(missing_asvs),
        )
    prob_subset = prob_df[["asv_id", "taxon", "prob"]].copy()
    prob_subset["prob"] = prob_subset["prob"].astype(float)
    return asv_df.loc[asv_df["read_count"] > 0, ["asv_id", "sample_id", "read_count"]].merge(
        prob_subset, on="asv_id", how="inner"
    )


def _mc_shannon_simpson(sub: pd.DataFrame, rng: np.random.Generator, n_draws: int) -> tuple[float, float]:
    """Mean Shannon and Simpson over n_draws in which every ASV of one sample is assigned wholly to a single
    species drawn from its (renormalised) probabilities P(j | x_i); diversity is computed on read counts."""
    asv_codes, asv_ids = pd.factorize(sub["asv_id"])
    tax_codes, taxa = pd.factorize(sub["taxon"])
    n_asv, n_tax = len(asv_ids), len(taxa)
    probs = np.zeros((n_asv, n_tax))
    np.add.at(probs, (asv_codes, tax_codes), sub["prob"].to_numpy())
    probs /= probs.sum(axis=1, keepdims=True)  # the stored probabilities drop values < 1e-4
    cdf = np.cumsum(probs, axis=1)
    u = rng.random((n_draws, n_asv))
    drawn = np.empty((n_draws, n_asv), dtype=np.int64)
    for i in range(n_asv):
        drawn[:, i] = np.minimum(np.searchsorted(cdf[i], u[:, i], side="right"), n_tax - 1)
    reads = sub.groupby(asv_codes)["read_count"].first().to_numpy(dtype=float)
    flat = (np.arange(n_draws)[:, None] * n_tax + drawn).ravel()
    counts = np.bincount(flat, weights=np.tile(reads, n_draws), minlength=n_draws * n_tax).reshape(n_draws, n_tax)
    p = counts / counts.sum(axis=1, keepdims=True)
    with np.errstate(divide="ignore", invalid="ignore"):
        h = -np.where(p > 0, p * np.log(p), 0.0).sum(axis=1)
    d = 1.0 - (p ** 2).sum(axis=1)
    return max(float(h.mean()), 0.0), max(float(d.mean()), 0.0)


def _compute_soft(
    asv_df: pd.DataFrame,
    pred_df: pd.DataFrame,
    prob_path: Path,
    seed: int = 0,
    n_draws: int = 200,
) -> list[dict]:
    """Soft-mode (CNN) diversity rows: expected diversity under the model's own uncertainty.

    * richness: analytic expected richness, sum_j [1 - prod_i (1 - P(j | x_i))].
    * Shannon, Simpson: Monte Carlo mean over *n_draws* draws (seeded) in which every ASV is assigned wholly
      to one species sampled from P(j | x_i); no reads are smeared over probability tails.
    """
    all_samples = sorted(asv_df["sample_id"].unique())
    merged = _soft_inputs(asv_df, pred_df, prob_path)
    # log P(taxon absent from ASV i) = log1p(-P); p = 1 gives -inf, i.e. present with certainty
    with np.errstate(divide="ignore"):
        merged["log_absent"] = np.log1p(-merged["prob"].clip(upper=1.0))
    present = merged.groupby(["sample_id", "taxon"], sort=False)["log_absent"].sum()
    richness_by_sample = (1.0 - np.exp(present)).groupby(level="sample_id").sum()
    by_sample = {sid: g for sid, g in merged.groupby("sample_id", sort=True)}

    rng = np.random.default_rng(seed)
    rows: list[dict] = []
    for sample in all_samples:  # sorted, so the random stream (and the output) is reproducible
        if sample in by_sample:
            h, d = _mc_shannon_simpson(by_sample[sample], rng, n_draws)
            r = float(richness_by_sample[sample])
        else:
            h, d, r = 0.0, 0.0, 0
        rows.append({"sample_id": sample, "method": "cnn", "mode": "soft", "richness": r, "shannon": h, "simpson": d})
    return rows


def expected_count_diversity(asv_table: Path, probabilities: Path) -> pd.DataFrame:
    """Shannon and Simpson of the expected counts E[n_j] = sum_i count_i * P(j | x_i) per sample.

    For comparison only: this smears each ASV's reads over its probability tail and overestimates diversity
    (the Shannon of expected abundances is not the expected Shannon). Columns: sample_id, shannon, simpson.
    """
    merged = _soft_inputs(_read_asv_table(Path(asv_table)), None, Path(probabilities))
    merged["expected"] = merged["read_count"] * merged["prob"]
    e = merged.groupby(["sample_id", "taxon"])["expected"].sum()
    rows = [{"sample_id": sid, "shannon": shannon(g.tolist()), "simpson": simpson(g.tolist())}
            for sid, g in e.groupby(level="sample_id")]
    return pd.DataFrame(rows, columns=["sample_id", "shannon", "simpson"])


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def compute_diversity(
    asv_table: Path,
    predictions: Path,
    out_path: Path,
    probabilities: Path | None = None,
    seed: int = 0,
    n_draws: int = 200,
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
    seed, n_draws:
        Random seed and number of Monte Carlo draws for soft-mode Shannon and Simpson.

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
        all_rows.extend(_compute_soft(asv_df, pred_df, probabilities, seed, n_draws))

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
    parser.add_argument("--seed", type=int, default=0, help="seed for the soft-mode Monte Carlo")
    parser.add_argument("--n-draws", type=int, default=200, help="Monte Carlo draws for soft Shannon/Simpson")
    args = parser.parse_args()
    compute_diversity(args.asv_table, args.predictions, args.out, args.probabilities, args.seed, args.n_draws)
