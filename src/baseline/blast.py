"""BLASTn taxonomic classifier baseline.

Runs makeblastdb (cached by database content hash) and blastn megablast,
then performs coverage filtering, LCA assignment, and identity capping.
"""

import argparse
import logging
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from src.baseline.common import (
    build_database_fasta,
    classify_from_hits,
    parse_hits,
    write_predictions,
)

log = logging.getLogger(__name__)

THREADS = min(4, os.cpu_count() or 1)


def ensure_blast_database(reference_dir: Path) -> Path:
    """Ensure BLAST database for train+val sequences exists and return db prefix path.

    Cached under reference_dir/blast/<hash_12>/db.
    """
    reference_dir = Path(reference_dir)
    fasta_content, db_hash = build_database_fasta(reference_dir)
    cache_dir = reference_dir / "blast" / db_hash
    db_prefix = cache_dir / "db"

    # Check if BLAST database files already exist
    if (cache_dir / "db.nin").exists() or (cache_dir / "db.nsq").exists():
        log.info("Reusing cached BLAST database at %s", db_prefix)
        return db_prefix

    if (
        shutil.which("makeblastdb") is None
        or shutil.which("blastn") is None
    ):
        raise RuntimeError(
            "BLAST+ tools not found in PATH. Install with: brew install blast"
        )

    log.info("Building BLAST database in %s", cache_dir)
    cache_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as td:
        tmp_fasta = Path(td) / "train_val_db.fasta"
        tmp_fasta.write_text(fasta_content)
        cmd = [
            "makeblastdb",
            "-dbtype",
            "nucl",
            "-in",
            str(tmp_fasta),
            "-out",
            str(db_prefix),
        ]
        try:
            subprocess.run(cmd, check=True, capture_output=True, text=True)
        except subprocess.CalledProcessError as e:
            raise RuntimeError(
                f"makeblastdb failed with exit code {e.returncode}:\n{e.stderr}"
            ) from e

    return db_prefix


def classify(
    asv_fasta: Path,
    reference_dir: Path,
    out_dir: Path,
    tau: float = 0.7,
) -> Path:
    """Classify ASVs against reference database using BLASTn (megablast).

    Parameters:
        asv_fasta: Path to query ASV FASTA file.
        reference_dir: Path to reference directory containing reference.fasta,
            reference_taxonomy.tsv, and split.tsv.
        out_dir: Output directory where predictions.tsv will be written.
        tau: Confidence threshold. Accepted for compatibility with classifier
            interface, but IGNORED by baselines (which use fixed identity thresholds).

    Returns:
        Path to written out_dir/predictions.tsv.
    """
    _ = tau  # tau is accepted and ignored per specification
    asv_fasta = Path(asv_fasta)
    reference_dir = Path(reference_dir)
    out_dir = Path(out_dir)

    if (
        shutil.which("makeblastdb") is None
        or shutil.which("blastn") is None
    ):
        raise RuntimeError(
            "BLAST+ tools not found in PATH. Install with: brew install blast"
        )

    db_prefix = ensure_blast_database(reference_dir)

    out_dir.mkdir(parents=True, exist_ok=True)
    pred_path = out_dir / "predictions.tsv"

    with tempfile.TemporaryDirectory() as td:
        tmp_dir = Path(td)
        res_file = tmp_dir / "blast_hits.tsv"

        cmd = [
            "blastn",
            "-task",
            "megablast",
            "-db",
            str(db_prefix),
            "-query",
            str(asv_fasta),
            "-max_target_seqs",
            "50",
            "-evalue",
            "1e-5",
            "-outfmt",
            "6 qseqid sseqid pident length qlen bitscore",
            "-num_threads",
            str(THREADS),
            "-out",
            str(res_file),
        ]
        try:
            subprocess.run(cmd, check=True, capture_output=True, text=True)
        except subprocess.CalledProcessError as e:
            raise RuntimeError(
                f"blastn failed with exit code {e.returncode}:\n{e.stderr}"
            ) from e

        hits_df = parse_hits(res_file)

    ref_tax = reference_dir / "reference_taxonomy.tsv"
    preds_df = classify_from_hits(
        asv_fasta=asv_fasta,
        hits_df=hits_df,
        reference_taxonomy_tsv=ref_tax,
        method="blast",
    )

    write_predictions(preds_df, pred_path)
    log.info("Classified %d ASVs with BLAST -> %s", len(preds_df), pred_path)
    return pred_path


def main() -> None:
    """CLI entrypoint for BLASTn classifier."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--asv-fasta", type=Path, required=True, help="Input ASV FASTA file"
    )
    parser.add_argument(
        "--reference-dir", type=Path, required=True, help="Reference directory"
    )
    parser.add_argument(
        "--out",
        "--out-dir",
        dest="out_dir",
        type=Path,
        required=True,
        help="Output directory",
    )
    parser.add_argument(
        "--tau",
        type=float,
        default=0.7,
        help="Confidence threshold (ignored for baselines)",
    )
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(message)s")
    classify(args.asv_fasta, args.reference_dir, args.out_dir, args.tau)


if __name__ == "__main__":
    main()
