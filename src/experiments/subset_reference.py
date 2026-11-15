"""Reference subsetting for reference-completeness experiments (T40).

Removes a given fraction of eligible reference species from training and validation,
keeping all test and held-out sequences untouched so that the evaluation sets remain
strictly identical across completeness fractions.
"""

from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path
from typing import Sequence

from Bio import SeqIO
import numpy as np
import pandas as pd

log = logging.getLogger(__name__)


def compute_r(original_train: set[str] | int, remaining_train: set[str] | int) -> float:
    """Compute R = remaining_train_species / original_train_species.

    Guards against division by zero if original_train is 0.
    Accepts either sets of species names or precomputed integer counts.
    """
    orig_n = len(original_train) if isinstance(original_train, set) else int(original_train)
    rem_n = len(remaining_train) if isinstance(remaining_train, set) else int(remaining_train)
    if orig_n == 0:
        return 0.0
    return float(rem_n / orig_n)


def subset_reference(
    reference_dir: Path,
    remove_fraction: float,
    seed: int,
    out_dir: Path,
) -> Path:
    """Create a subset reference directory with a fraction of species removed from train/val.

    Parameters
    ----------
    reference_dir : Path
        Source reference directory containing reference.fasta, reference_taxonomy.tsv,
        and split.tsv.
    remove_fraction : float
        Fraction of eligible species to remove; must be in [0, 1).
    seed : int
        RNG seed for selecting species to remove.
    out_dir : Path
        Destination directory to write the subset reference files.

    Returns
    -------
    Path
        out_dir
    """
    if not (0.0 <= remove_fraction < 1.0):
        raise ValueError(
            f"remove_fraction must be in [0, 1), got {remove_fraction}"
        )

    reference_dir = Path(reference_dir)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    # Read reference tables
    tax_path = reference_dir / "reference_taxonomy.tsv"
    split_path = reference_dir / "split.tsv"
    fasta_path = reference_dir / "reference.fasta"

    tax = pd.read_csv(tax_path, sep="\t", dtype=str, keep_default_na=False)
    split = pd.read_csv(split_path, sep="\t", dtype=str, keep_default_na=False)
    merged = tax.merge(split, on="accession")

    # Eligible species have >= 1 sequence in {train, val}
    eligible_mask = merged["split"].isin(["train", "val"])
    eligible_species = sorted(merged.loc[eligible_mask, "species"].unique().tolist())
    n_eligible = len(eligible_species)

    # Rounding: standard Python round(remove_fraction * n_eligible) (half-to-even)
    n_remove = int(round(remove_fraction * n_eligible))

    # Deterministic selection using sorted eligible species list
    rng = np.random.default_rng(seed)
    if n_remove > 0:
        chosen = rng.choice(eligible_species, size=n_remove, replace=False).tolist()
        removed_species = sorted(chosen)
    else:
        removed_species = []

    removed_set = set(removed_species)

    # Keep all test and heldout rows, plus train/val rows of non-removed species
    drop_mask = (merged["species"].isin(removed_set)) & (merged["split"].isin(["train", "val"]))
    kept_merged = merged.loc[~drop_mask]
    kept_accessions = set(kept_merged["accession"].tolist())

    # Count original vs remaining train species (species with >= 1 row split == "train")
    original_train_species = set(merged.loc[merged["split"] == "train", "species"].unique())
    remaining_train_species = set(kept_merged.loc[kept_merged["split"] == "train", "species"].unique())
    r_val = compute_r(original_train_species, remaining_train_species)

    # Filter taxonomy and split tables preserving source row order
    kept_tax = tax.loc[tax["accession"].isin(kept_accessions)]
    kept_split = split.loc[split["accession"].isin(kept_accessions)]

    kept_tax.to_csv(out_dir / "reference_taxonomy.tsv", sep="\t", index=False, lineterminator="\n")
    kept_split.to_csv(out_dir / "split.tsv", sep="\t", index=False, lineterminator="\n")

    # Filter reference.fasta preserving source sequence order, single-line uppercase
    records = [
        rec for rec in SeqIO.parse(fasta_path, "fasta")
        if rec.id in kept_accessions
    ]
    with open(out_dir / "reference.fasta", "w", encoding="utf-8", newline="\n") as f:
        for rec in records:
            f.write(f">{rec.id}\n{str(rec.seq).upper()}\n")

    # Write removed_species.txt (one per line, sorted)
    with open(out_dir / "removed_species.txt", "w", encoding="utf-8", newline="\n") as f:
        for sp in removed_species:
            f.write(f"{sp}\n")

    # Write subset_info.json
    subset_info = {
        "n_eligible": n_eligible,
        "n_removed": len(removed_species),
        "train_species_original": len(original_train_species),
        "train_species_remaining": len(remaining_train_species),
        "R": float(r_val),
        "remove_fraction": float(remove_fraction),
        "seed": int(seed),
    }
    with open(out_dir / "subset_info.json", "w", encoding="utf-8", newline="\n") as f:
        json.dump(subset_info, f, indent=2)
        f.write("\n")

    log.info(
        "subset_reference: frac=%.2f, seed=%d -> removed %d/%d species, R=%.4f -> %s",
        remove_fraction, seed, len(removed_species), n_eligible, r_val, out_dir,
    )
    return out_dir


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--reference-dir", type=Path, required=True, help="Source reference directory")
    p.add_argument("--remove-fraction", type=float, required=True, help="Fraction to remove in [0, 1)")
    p.add_argument("--seed", type=int, default=0, help="Random seed")
    p.add_argument("--out-dir", "--out", dest="out_dir", type=Path, required=True, help="Output directory")
    args = p.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    subset_reference(args.reference_dir, args.remove_fraction, args.seed, args.out_dir)


if __name__ == "__main__":
    main()
