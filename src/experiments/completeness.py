"""Reference-completeness experiment harness (T40).

Evaluates classifier accuracy and biodiversity estimation degradation as reference
completeness decreases (species removed at fractions 0, 0.2, 0.4, 0.6 across replicate seeds).
"""

from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path
import shutil
import time
from typing import Sequence

import numpy as np
import pandas as pd

from src.diversity.metrics import compute_diversity
from src.evaluation.metrics import evaluate
from src.experiments.subset_reference import subset_reference
from src.models.classify import classify as cnn_classify
from src.models.train import train as cnn_train

log = logging.getLogger(__name__)

RESULTS_COLUMNS: list[str] = [
    "fraction",
    "R",
    "rep",
    "method",
    "mode",
    "rank",
    "subset",
    "accuracy",
    "f1",
    "ece",
    "richness_abs_err",
    "shannon_abs_err",
    "simpson_abs_err",
]


def recompute_truth_in_reference(
    mock_truth_path: Path,
    subset_reference_dir: Path,
    out_truth_path: Path,
) -> Path:
    """Copy mock_dir/truth.tsv but recompute in_reference ('true'/'false') for this run.

    A species is in_reference iff it has at least one train or val row in this run's subset split.tsv.
    Species removed from training count as novel ('false'); heldout species remain 'false'.
    """
    tax = pd.read_csv(subset_reference_dir / "reference_taxonomy.tsv", sep="\t", dtype=str, keep_default_na=False)
    split = pd.read_csv(subset_reference_dir / "split.tsv", sep="\t", dtype=str, keep_default_na=False)
    m = tax.merge(split, on="accession")

    train_val_species = set(m.loc[m["split"].isin(["train", "val"]), "species"].unique())

    truth_df = pd.read_csv(mock_truth_path, sep="\t", dtype=str, keep_default_na=False)
    truth_df["in_reference"] = truth_df["species"].apply(
        lambda sp: "true" if sp in train_val_species else "false"
    )

    out_truth_path = Path(out_truth_path)
    out_truth_path.parent.mkdir(parents=True, exist_ok=True)
    truth_df.to_csv(out_truth_path, sep="\t", index=False, lineterminator="\n")
    return out_truth_path


def compute_diversity_errors(
    diversity: pd.DataFrame | Path,
    diversity_truth: pd.DataFrame | Path,
) -> pd.DataFrame:
    """Compute per-sample absolute error to diversity_truth.tsv, then mean over samples per (method, mode).

    Returns DataFrame with columns: method, mode, richness_abs_err, shannon_abs_err, simpson_abs_err.
    """
    if isinstance(diversity, (str, Path)):
        div_df = pd.read_csv(diversity, sep="\t", dtype=str, keep_default_na=False)
    else:
        div_df = diversity.copy()

    if isinstance(diversity_truth, (str, Path)):
        truth_df = pd.read_csv(diversity_truth, sep="\t", dtype=str, keep_default_na=False)
    else:
        truth_df = diversity_truth.copy()

    # Convert numeric metric columns
    for col in ("richness", "shannon", "simpson"):
        div_df[col] = pd.to_numeric(div_df[col], errors="coerce")
        truth_df[col] = pd.to_numeric(truth_df[col], errors="coerce")

    # Truth has 1 row per sample_id
    truth_cols = ["sample_id", "richness", "shannon", "simpson"]
    merged = div_df.merge(truth_df[truth_cols], on="sample_id", suffixes=("", "_truth"))

    merged["richness_abs_err"] = (merged["richness"] - merged["richness_truth"]).abs()
    merged["shannon_abs_err"] = (merged["shannon"] - merged["shannon_truth"]).abs()
    merged["simpson_abs_err"] = (merged["simpson"] - merged["simpson_truth"]).abs()

    grouped = (
        merged.groupby(["method", "mode"], as_index=False, sort=False)[
            ["richness_abs_err", "shannon_abs_err", "simpson_abs_err"]
        ]
        .mean()
    )
    return grouped


def build_results_rows(
    fraction: float,
    r_val: float,
    rep: int,
    metrics_df: pd.DataFrame,
    diversity_errors_df: pd.DataFrame,
) -> pd.DataFrame:
    """Combine classification rows (from metrics.tsv) and diversity error rows into the frozen schema."""
    rows: list[dict] = []

    # 1. Classification rows
    for _, m_row in metrics_df.iterrows():
        ece_raw = m_row.get("ece", "")
        ece_str = ""
        if pd.notna(ece_raw) and str(ece_raw).lower() not in ("nan", "none", ""):
            try:
                ece_str = str(float(ece_raw))
            except (ValueError, TypeError):
                ece_str = ""

        acc_raw = m_row.get("accuracy", "")
        acc_str = ""
        if pd.notna(acc_raw) and str(acc_raw).lower() not in ("nan", "none", ""):
            try:
                acc_str = str(float(acc_raw))
            except (ValueError, TypeError):
                acc_str = ""

        f1_raw = m_row.get("f1", "")
        f1_str = ""
        if pd.notna(f1_raw) and str(f1_raw).lower() not in ("nan", "none", ""):
            try:
                f1_str = str(float(f1_raw))
            except (ValueError, TypeError):
                f1_str = ""

        rows.append({
            "fraction": float(fraction),
            "R": float(r_val),
            "rep": int(rep),
            "method": str(m_row["method"]),
            "mode": "",
            "rank": str(m_row["rank"]),
            "subset": str(m_row["subset"]),
            "accuracy": acc_str,
            "f1": f1_str,
            "ece": ece_str,
            "richness_abs_err": "",
            "shannon_abs_err": "",
            "simpson_abs_err": "",
        })

    # 2. Diversity rows
    for _, d_row in diversity_errors_df.iterrows():
        rows.append({
            "fraction": float(fraction),
            "R": float(r_val),
            "rep": int(rep),
            "method": str(d_row["method"]),
            "mode": str(d_row["mode"]),
            "rank": "",
            "subset": "",
            "accuracy": "",
            "f1": "",
            "ece": "",
            "richness_abs_err": str(float(d_row["richness_abs_err"])),
            "shannon_abs_err": str(float(d_row["shannon_abs_err"])),
            "simpson_abs_err": str(float(d_row["simpson_abs_err"])),
        })

    return pd.DataFrame(rows, columns=RESULTS_COLUMNS)


def _run_single_method(
    method: str,
    asv_fasta: Path,
    reference_dir: Path,
    method_out_dir: Path,
) -> Path:
    """Execute classification for a single method, raising RuntimeError on failure."""
    method_out_dir.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    try:
        if method == "cnn":
            cfg_path = reference_dir / "model" / "config.json"
            tau = 0.7
            if cfg_path.exists():
                try:
                    cfg = json.loads(cfg_path.read_text())
                    tau = float(cfg.get("tau", 0.7))
                except Exception as exc:
                    log.warning("Could not read tau from config.json (%s), using 0.7", exc)
            log.info("Running CNN classification with tau=%.2f", tau)
            res = cnn_classify(asv_fasta, reference_dir, method_out_dir, tau=tau)
        elif method == "mmseqs2":
            from src.baseline.mmseqs import classify as mmseqs_classify
            res = mmseqs_classify(asv_fasta, reference_dir, method_out_dir)
        elif method == "blast":
            from src.baseline.blast import classify as blast_classify
            res = blast_classify(asv_fasta, reference_dir, method_out_dir)
        else:
            raise ValueError(f"Unknown classification method: '{method}'")
        log.info("Method '%s' classification completed in %.2fs", method, time.time() - t0)
        return res
    except Exception as exc:
        log.error("Classification failed for method '%s': %s", method, exc)
        raise RuntimeError(f"Classification failed for method '{method}': {exc}") from exc


def run_completeness(
    reference_dir: Path,
    mock_dir: Path,
    out: Path = Path("data/runs/completeness"),
    fractions: Sequence[float] = (0.0, 0.2, 0.4, 0.6),
    reps: int = 3,
    epochs: int = 30,
    skip_existing: bool = False,
    methods: Sequence[str] = ("cnn", "mmseqs2", "blast"),
) -> Path:
    """Run reference completeness experiments across fractions and replicate seeds."""
    reference_dir = Path(reference_dir)
    mock_dir = Path(mock_dir)
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    results_path = out / "results.tsv"

    # Track all runs
    total_runs = len(fractions) * reps
    run_idx = 0

    for fraction in fractions:
        for rep in range(reps):
            run_idx += 1
            seed = rep
            run_dir = out / f"f{fraction:.2f}_rep{rep}"
            done_file = run_dir / "DONE"

            # Check skip-existing
            if skip_existing and done_file.exists() and results_path.exists():
                existing_df = pd.read_csv(results_path, sep="\t", dtype=str, keep_default_na=False)
                has_rows = (
                    (pd.to_numeric(existing_df["fraction"], errors="coerce").round(4) == round(fraction, 4))
                    & (pd.to_numeric(existing_df["rep"], errors="coerce") == rep)
                ).any()
                if has_rows:
                    log.info(
                        "[%d/%d] Skipping fraction=%.2f rep=%d (--skip-existing, DONE exists)",
                        run_idx, total_runs, fraction, rep,
                    )
                    continue

            run_start_time = time.time()
            log.info(
                "[%d/%d] Starting fraction=%.2f rep=%d (seed=%d, epochs=%d)",
                run_idx, total_runs, fraction, rep, seed, epochs,
            )
            run_dir.mkdir(parents=True, exist_ok=True)

            # 1. subset_reference
            sub_ref_dir = run_dir / "reference"
            subset_reference(reference_dir, fraction, seed, sub_ref_dir)
            with open(sub_ref_dir / "subset_info.json", "r", encoding="utf-8") as f:
                sub_info = json.load(f)
            r_val = float(sub_info.get("R", 0.0))
            log.info("Subsetting complete: R=%.4f (train species %d -> %d)",
                     r_val, sub_info.get("train_species_original", 0), sub_info.get("train_species_remaining", 0))

            # 2. train CNN if requested
            if "cnn" in methods:
                t0_tr = time.time()
                cnn_train(sub_ref_dir, seed=seed, epochs=epochs)
                log.info("CNN training completed in %.2fs", time.time() - t0_tr)

            # 3. classify with each method
            asv_fasta = mock_dir / "asv.fasta"
            pred_dfs = []
            cnn_prob_parquet: Path | None = None

            for m in methods:
                m_out = run_dir / m
                _run_single_method(m, asv_fasta, sub_ref_dir, m_out)
                pred_p = m_out / "predictions.tsv"
                pred_dfs.append(pd.read_csv(pred_p, sep="\t", dtype=str, keep_default_na=False))
                if m == "cnn" and (m_out / "probabilities.parquet").exists():
                    cnn_prob_parquet = run_dir / "probabilities.parquet"
                    shutil.copy2(m_out / "probabilities.parquet", cnn_prob_parquet)

            # 4. Recompute in_reference for this run's truth.tsv
            run_truth = run_dir / "truth.tsv"
            recompute_truth_in_reference(mock_dir / "truth.tsv", sub_ref_dir, run_truth)

            # 5. Concatenate predictions.tsv
            combined_preds = pd.concat(pred_dfs, ignore_index=True)
            run_preds = run_dir / "predictions.tsv"
            combined_preds.to_csv(run_preds, sep="\t", index=False, lineterminator="\n")

            # 6. evaluate
            run_metrics = run_dir / "metrics.tsv"
            evaluate(
                predictions=run_preds,
                truth=run_truth,
                reference_taxonomy=sub_ref_dir / "reference_taxonomy.tsv",
                out_path=run_metrics,
                probabilities=cnn_prob_parquet,
            )
            metrics_df = pd.read_csv(run_metrics, sep="\t", dtype=str, keep_default_na=False)

            # 7. compute_diversity and calculate diversity errors
            run_diversity = run_dir / "diversity.tsv"
            compute_diversity(
                asv_table=mock_dir / "asv_table.tsv",
                predictions=run_preds,
                out_path=run_diversity,
                probabilities=cnn_prob_parquet,
                seed=seed,
            )
            diversity_errors_df = compute_diversity_errors(
                diversity=run_diversity,
                diversity_truth=mock_dir / "diversity_truth.tsv",
            )

            # 8. Build rows for results.tsv
            new_run_rows = build_results_rows(fraction, r_val, rep, metrics_df, diversity_errors_df)

            # 9. Atomic write to results.tsv & write DONE marker
            if results_path.exists():
                existing_df = pd.read_csv(results_path, sep="\t", dtype=str, keep_default_na=False)
                # Drop any prior rows matching this fraction and rep to prevent duplication
                drop_mask = (
                    (pd.to_numeric(existing_df["fraction"], errors="coerce").round(4) == round(fraction, 4))
                    & (pd.to_numeric(existing_df["rep"], errors="coerce") == rep)
                )
                filtered_df = existing_df.loc[~drop_mask]
                updated_df = pd.concat([filtered_df, new_run_rows], ignore_index=True)
            else:
                updated_df = new_run_rows

            updated_df.to_csv(results_path, sep="\t", index=False, lineterminator="\n")
            done_file.write_text("DONE\n", encoding="utf-8")
            log.info(
                "[%d/%d] Finished fraction=%.2f rep=%d in %.2fs (R=%.4f)",
                run_idx, total_runs, fraction, rep, time.time() - run_start_time, r_val,
            )

    log.info("run_completeness completed -> %s", results_path)
    return results_path


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--reference-dir", type=Path, required=True, help="Reference directory")
    p.add_argument("--mock-dir", type=Path, required=True, help="Mock community directory")
    p.add_argument("--fractions", type=float, nargs="+", default=[0.0, 0.2, 0.4, 0.6], help="Fractions to remove")
    p.add_argument("--reps", type=int, default=3, help="Replicates per fraction")
    p.add_argument("--out", type=Path, default=Path("data/runs/completeness"), help="Output directory")
    p.add_argument("--epochs", type=int, default=30, help="Training epochs")
    p.add_argument("--skip-existing", action="store_true", help="Skip runs with DONE marker and results")
    p.add_argument("--methods", type=str, nargs="+", default=["cnn", "mmseqs2", "blast"], help="Classification methods")
    args = p.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", datefmt="%H:%M:%S")
    run_completeness(
        reference_dir=args.reference_dir,
        mock_dir=args.mock_dir,
        out=args.out,
        fractions=args.fractions,
        reps=args.reps,
        epochs=args.epochs,
        skip_existing=args.skip_existing,
        methods=args.methods,
    )


if __name__ == "__main__":
    main()
