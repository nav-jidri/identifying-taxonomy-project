"""Pipeline entry point for taxonomic classification and biodiversity assessment.

Executes classification across requested methods (CNN, MMseqs2, BLASTn),
performs novelty clustering on low-confidence CNN predictions, computes hard
and soft alpha-diversity, evaluates against ground truth (if provided),
and writes a consolidated run directory suitable for downstream analysis and web apps.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
from pathlib import Path
import shutil
import time
from typing import Sequence

import numpy as np
import pandas as pd
import torch
from Bio import SeqIO

from src.diversity.metrics import compute_diversity
from src.evaluation.metrics import evaluate
from src.models.classify import classify as cnn_classify
from src.uncertainty.novelty import cluster_unresolved, evaluate_novelty
from src.utils.device import set_seed

log = logging.getLogger(__name__)

ALLOWED_METHODS = ("cnn", "cnn_verified", "mmseqs2", "blast")
PREDICTION_COLUMNS = [
    "asv_id",
    "method",
    "predicted_taxon",
    "rank",
    "confidence",
    "status",
    "cluster_id",
]


def _read_table(path: Path) -> pd.DataFrame:
    return pd.read_csv(path, sep="\t", dtype=str, keep_default_na=False)


def _write_table(df: pd.DataFrame, path: Path) -> None:
    df.to_csv(path, sep="\t", index=False, lineterminator="\n")


def validate_inputs(
    asv_fasta: Path,
    asv_table: Path,
    samples: Path,
    reference_dir: Path,
    methods: Sequence[str],
    truth: Path | None = None,
) -> tuple[list[str], list[str]]:
    """Validate all input files, methods, IDs, and prerequisites.

    Returns (fasta_asv_ids, sample_ids).
    Raises FileNotFoundError or ValueError on validation failure.
    """
    for name, p in [
        ("ASV FASTA", asv_fasta),
        ("ASV table", asv_table),
        ("Samples file", samples),
    ]:
        if not p.is_file():
            raise FileNotFoundError(f"{name} not found: {p}")

    if not reference_dir.is_dir():
        raise FileNotFoundError(f"Reference directory not found: {reference_dir}")

    ref_tax = reference_dir / "reference_taxonomy.tsv"
    if not ref_tax.is_file():
        raise FileNotFoundError(f"Reference taxonomy not found: {ref_tax}")

    if truth is not None and not truth.is_file():
        raise FileNotFoundError(f"Truth file not found: {truth}")

    if not methods:
        raise ValueError("At least one method must be requested.")

    invalid_methods = [m for m in methods if m not in ALLOWED_METHODS]
    if invalid_methods:
        raise ValueError(
            f"Invalid method(s): {invalid_methods}. Allowed methods: {list(ALLOWED_METHODS)}"
        )

    if "cnn" in methods or "cnn_verified" in methods:
        model_dir = reference_dir / "model"
        if not model_dir.is_dir():
            raise FileNotFoundError(
                f"Model directory not found at '{model_dir}' (required for CNN method)"
            )
        for req in ["model.pt", "labels.json", "temperature.json", "config.json"]:
            if not (model_dir / req).is_file():
                raise FileNotFoundError(
                    f"Required model artifact '{req}' not found in {model_dir}"
                )

    records = list(SeqIO.parse(asv_fasta, "fasta"))
    fasta_asv_ids = [r.id for r in records]
    fasta_asv_set = set(fasta_asv_ids)
    if not fasta_asv_ids:
        raise ValueError(f"No FASTA records found in {asv_fasta}")

    asv_df = _read_table(asv_table)
    for col in ["asv_id", "sample_id", "read_count"]:
        if col not in asv_df.columns:
            raise ValueError(f"Missing required column '{col}' in {asv_table}")

    table_asv_set = set(asv_df["asv_id"])
    missing_asvs = table_asv_set - fasta_asv_set
    if missing_asvs:
        raise ValueError(
            f"asv_table contains {len(missing_asvs)} asv_id(s) not found in asv_fasta: "
            f"{sorted(missing_asvs)[:5]}"
        )

    samples_df = _read_table(samples)
    if "sample_id" not in samples_df.columns:
        raise ValueError(f"Missing required column 'sample_id' in {samples}")

    samples_set = set(samples_df["sample_id"])
    missing_samples = set(asv_df["sample_id"]) - samples_set
    if missing_samples:
        raise ValueError(
            f"asv_table contains {len(missing_samples)} sample_id(s) not found in samples: "
            f"{sorted(missing_samples)[:5]}"
        )

    return fasta_asv_ids, list(samples_df["sample_id"])


def resolve_tau(reference_dir: Path, explicit_tau: float | None = None) -> float:
    """Determine tau: explicit value if passed, else from model/config.json, else 0.7."""
    if explicit_tau is not None:
        return float(explicit_tau)
    cfg_path = reference_dir / "model" / "config.json"
    if cfg_path.is_file():
        try:
            cfg = json.loads(cfg_path.read_text())
            if "tau" in cfg:
                return float(cfg["tau"])
        except Exception as exc:
            log.warning("Could not read tau from %s: %s; using 0.7", cfg_path, exc)
    return 0.7


def run_pipeline(
    asv_fasta: Path,
    asv_table: Path,
    samples: Path,
    reference_dir: Path,
    out: Path,
    truth: Path | None = None,
    methods: Sequence[str] = ALLOWED_METHODS,
    tau: float | None = None,
    seed: int = 0,
) -> Path:
    """Execute the taxonomic classification and biodiversity assessment pipeline."""
    total_start = time.time()
    timings: dict[str, float] = {}

    asv_fasta = Path(asv_fasta)
    asv_table = Path(asv_table)
    samples = Path(samples)
    reference_dir = Path(reference_dir)
    out = Path(out)
    truth = Path(truth) if truth is not None else None

    # Seeding
    set_seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)

    # 1. Validation
    t0 = time.time()
    fasta_asv_ids, sample_ids = validate_inputs(
        asv_fasta=asv_fasta,
        asv_table=asv_table,
        samples=samples,
        reference_dir=reference_dir,
        methods=methods,
        truth=truth,
    )
    timings["validation"] = round(time.time() - t0, 3)

    out.mkdir(parents=True, exist_ok=True)
    resolved_tau = resolve_tau(reference_dir, tau)
    log.info(
        "Starting pipeline: methods=%s, tau=%.3f, seed=%d, out=%s",
        list(methods),
        resolved_tau,
        seed,
        out,
    )

    # 2. Classification
    pred_dfs: list[pd.DataFrame] = []
    cnn_prob_file: Path | None = None
    novelty_pred_file: Path | None = None
    n_clusters: int | None = None

    for m in methods:
        m_start = time.time()
        m_out = out / m
        m_out.mkdir(parents=True, exist_ok=True)

        if m == "cnn":
            log.info("Classifying with CNN (tau=%.3f)...", resolved_tau)
            cnn_pred_path = cnn_classify(asv_fasta, reference_dir, m_out, tau=resolved_tau)
            cnn_prob_src = m_out / "probabilities.parquet"
            if cnn_prob_src.exists():
                cnn_prob_file = out / "probabilities.parquet"
                shutil.copy2(cnn_prob_src, cnn_prob_file)

            # 3. Novelty clustering
            log.info("Clustering unresolved ASVs...")
            t_nov = time.time()
            novelty_out = out / "novelty"
            novelty_pred_file = cluster_unresolved(
                asv_fasta=asv_fasta,
                predictions=cnn_pred_path,
                reference_dir=reference_dir,
                out_dir=novelty_out,
            )
            timings["novelty_clustering"] = round(time.time() - t_nov, 3)

            cnn_df = _read_table(novelty_pred_file)
            c_ids = set(cnn_df["cluster_id"]) - {"", "-1"}
            n_clusters = len(c_ids) if (cnn_df["cluster_id"] != "").any() else None
            pred_dfs.append(cnn_df)

        elif m == "cnn_verified":
            log.info("Classifying with CNN + alignment verification of species calls (tau=%.3f)...", resolved_tau)
            from src.models.verify import classify as verified_classify

            pred_dfs.append(_read_table(verified_classify(asv_fasta, reference_dir, m_out, tau=resolved_tau)))

        elif m == "mmseqs2":
            log.info("Classifying with MMseqs2...")
            from src.baseline.mmseqs import classify as mmseqs_classify

            mm_pred = mmseqs_classify(asv_fasta, reference_dir, m_out)
            pred_dfs.append(_read_table(mm_pred))

        elif m == "blast":
            log.info("Classifying with BLASTn...")
            from src.baseline.blast import classify as blast_classify

            bl_pred = blast_classify(asv_fasta, reference_dir, m_out)
            pred_dfs.append(_read_table(bl_pred))

        timings[f"classify_{m}"] = round(time.time() - m_start, 3)

    # 4. Consolidated predictions.tsv
    t_cat = time.time()
    combined_preds = pd.concat(pred_dfs, ignore_index=True)
    for col in PREDICTION_COLUMNS:
        if col not in combined_preds.columns:
            combined_preds[col] = ""
    combined_preds = combined_preds[PREDICTION_COLUMNS]
    out_preds_path = out / "predictions.tsv"
    _write_table(combined_preds, out_preds_path)
    timings["concatenate_predictions"] = round(time.time() - t_cat, 3)

    # 5. Diversity
    log.info("Computing diversity...")
    t_div = time.time()
    out_diversity_path = out / "diversity.tsv"
    compute_diversity(
        asv_table=asv_table,
        predictions=out_preds_path,
        out_path=out_diversity_path,
        probabilities=cnn_prob_file,
        seed=seed,
    )
    timings["diversity"] = round(time.time() - t_div, 3)

    # 6. Evaluation (if truth provided)
    if truth is not None:
        t_eval = time.time()
        # Ensure a copy of truth.tsv is in out/ for downstream figure scripts
        if truth != out / "truth.tsv":
            shutil.copy2(truth, out / "truth.tsv")

        out_metrics_path = out / "metrics.tsv"
        evaluate(
            predictions=out_preds_path,
            truth=truth,
            reference_taxonomy=reference_dir / "reference_taxonomy.tsv",
            out_path=out_metrics_path,
            probabilities=cnn_prob_file,
        )

        # Novelty metrics if CNN ran
        if "cnn" in methods and novelty_pred_file is not None:
            evaluate_novelty(
                predictions=novelty_pred_file,
                truth=truth,
                probabilities=cnn_prob_file,
                out_path=out / "novelty_metrics.json",
            )

        # Copy diversity_truth.tsv if present next to truth
        div_truth_src = truth.parent / "diversity_truth.tsv"
        if div_truth_src.is_file():
            shutil.copy2(div_truth_src, out / "diversity_truth.tsv")

        timings["evaluation"] = round(time.time() - t_eval, 3)

    # 7. Copy samples.tsv
    shutil.copy2(samples, out / "samples.tsv")

    # 8. Compute status counts per method
    status_counts: dict[str, dict[str, int]] = {}
    for m in methods:
        m_preds = combined_preds[combined_preds["method"] == m]
        assigned = int((m_preds["status"] == "assigned").sum())
        low_conf = int((m_preds["status"] == "low_confidence").sum())
        unres = int((m_preds["status"] == "unresolved").sum())
        status_counts[m] = {
            "assigned": assigned,
            "low_confidence": low_conf,
            "unresolved": unres,
        }

    # Record all written files relative to out
    written_files: list[str] = []
    for root, _, files in os.walk(out):
        for f in files:
            full_path = Path(root) / f
            rel = full_path.relative_to(out).as_posix()
            if rel != "run_summary.json":
                written_files.append(rel)
    written_files.append("run_summary.json")
    written_files.sort()

    total_time = round(time.time() - total_start, 3)
    timings["total"] = total_time

    summary = {
        "methods": list(methods),
        "tau": resolved_tau,
        "seed": seed,
        "truth_provided": truth is not None,
        "n_asvs": len(fasta_asv_ids),
        "n_samples": len(set(sample_ids)),
        "status_counts": status_counts,
        "n_clusters": n_clusters,
        "timings_seconds": timings,
        "files_written": written_files,
    }
    (out / "run_summary.json").write_text(json.dumps(summary, indent=2))
    log.info("Pipeline complete in %.2fs -> %s", total_time, out)
    return out


def main() -> None:
    """CLI for the pipeline entry point."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--asv-fasta", type=Path, required=True, help="Path to asv.fasta")
    parser.add_argument("--asv-table", type=Path, required=True, help="Path to asv_table.tsv")
    parser.add_argument("--samples", type=Path, required=True, help="Path to samples.tsv")
    parser.add_argument(
        "--reference-dir", type=Path, required=True, help="Reference directory"
    )
    parser.add_argument("--out", type=Path, required=True, help="Output directory")
    parser.add_argument("--truth", type=Path, default=None, help="Optional truth.tsv")
    parser.add_argument(
        "--methods",
        nargs="+",
        default=list(ALLOWED_METHODS),
        choices=list(ALLOWED_METHODS),
        help="Classification methods to run",
    )
    parser.add_argument(
        "--tau",
        type=float,
        default=None,
        help="Classification threshold tau (default: from reference_dir/model/config.json, else 0.7)",
    )
    parser.add_argument("--seed", type=int, default=0, help="Random seed (default: 0)")

    args = parser.parse_args()
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s"
    )
    run_pipeline(
        asv_fasta=args.asv_fasta,
        asv_table=args.asv_table,
        samples=args.samples,
        reference_dir=args.reference_dir,
        out=args.out,
        truth=args.truth,
        methods=args.methods,
        tau=args.tau,
        seed=args.seed,
    )


if __name__ == "__main__":
    main()
