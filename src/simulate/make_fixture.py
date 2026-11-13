"""src/simulate/make_fixture.py

Generate a fully deterministic synthetic reference fixture (36 species, 108 sequences,
length 170 bp) and a mock community derived from it.

CLI:
    uv run python -m src.simulate.make_fixture --out tests/fixtures --seed 0

Writes:
    tests/fixtures/reference/  reference.fasta, reference_taxonomy.tsv, split.tsv
    tests/fixtures/mock/       asv.fasta, asv_table.tsv, samples.tsv, truth.tsv,
                                diversity_truth.tsv
"""

from __future__ import annotations

import argparse
import logging
import random
from pathlib import Path

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
N_FAMILIES = 3
N_GENERA_PER_FAMILY = 3
N_SPECIES_PER_GENUS = 4
N_SEQS_PER_SPECIES = 3
SEQ_LEN = 170
BASES = list("ACGT")

ORDER_NAME = "Fakiformes"
CLASS_NAME = "Actinopterygii"

# Substitution rates (tree-like hierarchy)
FAMILY_GENUS_RATE = 0.08   # 8 % of positions differ genus -> family root
GENUS_SPECIES_RATE = 0.03  # 3 %
SPECIES_SEQ_RATE = 0.005   # 0.5 %

# Heldout fraction
HELDOUT_FRACTION = 0.15

# Family suffixes
FAMILY_SUFFIX = "idae"


# ---------------------------------------------------------------------------
# Name generation helpers
# ---------------------------------------------------------------------------

def _make_family_names() -> list[str]:
    roots = ["Alpha", "Beta", "Gamma"]
    return [r + FAMILY_SUFFIX for r in roots]


def _make_genus_names() -> list[list[str]]:
    """Return genus_names[family_idx][genus_idx]."""
    prefixes = [
        ["Alph", "Bleph", "Cleph"],
        ["Delt", "Epil", "Fentl"],
        ["Gamm", "Helm", "Iamb"],
    ]
    suffixes = ["us", "ia", "on"]
    return [
        [prefixes[fi][gi] + suffixes[gi] for gi in range(N_GENERA_PER_FAMILY)]
        for fi in range(N_FAMILIES)
    ]


def _make_species_epithet_names() -> list[str]:
    """Return 4 unique lowercase epithets."""
    return ["alba", "nigra", "rubra", "virens"]


# ---------------------------------------------------------------------------
# Sequence generation
# ---------------------------------------------------------------------------

def _random_seq(rng: np.random.Generator, length: int) -> str:
    return "".join(rng.choice(BASES, size=length))


def _apply_subs_exact(rng: np.random.Generator, seq: str, rate: float) -> str:
    """Return a new sequence with ~rate * len positions substituted (must change)."""
    n = len(seq)
    n_subs = max(1, int(rng.binomial(n, rate)))
    n_subs = min(n_subs, n)
    positions = rng.choice(n, size=n_subs, replace=False)
    seq_arr = list(seq)
    for pos in positions:
        old = seq_arr[pos]
        candidates = [b for b in BASES if b != old]
        seq_arr[pos] = rng.choice(candidates)
    return "".join(seq_arr)


# ---------------------------------------------------------------------------
# Reference generation
# ---------------------------------------------------------------------------

def _build_reference(rng: np.random.Generator) -> tuple[list[dict], list[dict]]:
    """Return (fasta_records, taxonomy_rows) for 36 species x 3 seqs = 108 sequences."""
    family_names = _make_family_names()
    genus_names = _make_genus_names()
    species_epithets = _make_species_epithet_names()

    all_seqs: set[str] = set()
    fasta_records: list[dict] = []
    taxonomy_rows: list[dict] = []

    accession_counter = 1

    for fi, fam in enumerate(family_names):
        # Family root sequence
        while True:
            fam_root = _random_seq(rng, SEQ_LEN)
            if fam_root not in all_seqs:
                break

        for gi, gen in enumerate(genus_names[fi]):
            # Genus sequence
            while True:
                gen_seq = _apply_subs_exact(rng, fam_root, FAMILY_GENUS_RATE)
                if gen_seq not in all_seqs:
                    break

            for si, epithet in enumerate(species_epithets):
                binomial = f"{gen} {epithet}"  # e.g. "Alphus alba"
                # Species sequence
                while True:
                    sp_seq = _apply_subs_exact(rng, gen_seq, GENUS_SPECIES_RATE)
                    if sp_seq not in all_seqs:
                        break

                for _seq_i in range(N_SEQS_PER_SPECIES):
                    while True:
                        seq = _apply_subs_exact(rng, sp_seq, SPECIES_SEQ_RATE)
                        if seq not in all_seqs:
                            break
                    all_seqs.add(seq)

                    acc = f"FAKE{accession_counter:06d}"
                    accession_counter += 1

                    fasta_records.append({"accession": acc, "sequence": seq})
                    taxonomy_rows.append({
                        "accession": acc,
                        "species": binomial,
                        "genus": gen,
                        "family": fam,
                        "order": ORDER_NAME,
                        "class": CLASS_NAME,
                    })

    return fasta_records, taxonomy_rows


# ---------------------------------------------------------------------------
# Split generation (re-implement T10 rules, no imports from teammate modules)
# ---------------------------------------------------------------------------

def _build_split(
    taxonomy_rows: list[dict],
    rng: np.random.Generator,
) -> list[dict]:
    """Assign train/val/test/heldout to each accession.

    Rules (T10, re-implemented):
    - Choose round(0.15 * n_species) species as heldout, only from genera >= 2 species.
    - All seqs of heldout species -> heldout.
    - For every other species (3 seqs): shuffle, 1->test, 1->val, 1->train.
    """
    # Build species -> list of accessions (in order)
    species_to_accs: dict[str, list[str]] = {}
    genus_to_species: dict[str, set[str]] = {}
    for row in taxonomy_rows:
        sp = row["species"]
        gen = row["genus"]
        species_to_accs.setdefault(sp, []).append(row["accession"])
        genus_to_species.setdefault(gen, set()).add(sp)  # type: ignore[arg-type]

    # Convert sets to sorted lists for determinism
    genus_to_species_list: dict[str, list[str]] = {
        g: sorted(sps) for g, sps in genus_to_species.items()  # type: ignore[arg-type]
    }

    all_species = sorted(species_to_accs.keys())
    n_species = len(all_species)
    n_heldout = round(HELDOUT_FRACTION * n_species)  # 5

    # Eligible genera (>= 2 species)
    eligible_species: list[str] = []
    for gen, sps in genus_to_species_list.items():
        if len(sps) >= 2:
            eligible_species.extend(sps)
    eligible_species = sorted(eligible_species)

    # Sample heldout species
    inner_rng = np.random.default_rng(int(rng.integers(0, 2**31)))
    heldout_species = set(
        inner_rng.choice(eligible_species, size=n_heldout, replace=False).tolist()
    )

    split_rows: list[dict] = []
    for sp in all_species:
        accs = list(species_to_accs[sp])  # already in sequential order
        if sp in heldout_species:
            for acc in accs:
                split_rows.append({"accession": acc, "split": "heldout"})
        else:
            # Shuffle deterministically, then assign test, val, train
            indices = list(range(len(accs)))
            inner_rng.shuffle(indices)
            assignments = ["test", "val", "train"]
            for idx, label in zip(indices, assignments):
                split_rows.append({"accession": accs[idx], "split": label})

    return split_rows


# ---------------------------------------------------------------------------
# File writers
# ---------------------------------------------------------------------------

def _write_fasta(records: list[dict], path: Path) -> None:
    lines = []
    for r in records:
        lines.append(f">{r['accession']}\n{r['sequence']}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _write_tsv(rows: list[dict], columns: list[str], path: Path) -> None:
    df = pd.DataFrame(rows, columns=columns)
    df.to_csv(path, sep="\t", index=False, lineterminator="\n")


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def make_fixture(out_dir: Path, seed: int = 0) -> Path:
    """Generate tests/fixtures/reference/ and tests/fixtures/mock/.

    Returns out_dir.
    """
    logging.basicConfig(level=logging.INFO)
    logger.info("make_fixture seed=%d out_dir=%s", seed, out_dir)

    rng = np.random.default_rng(seed)

    # --- reference/ ---
    ref_dir = out_dir / "reference"
    ref_dir.mkdir(parents=True, exist_ok=True)

    logger.info("Building reference sequences …")
    fasta_records, taxonomy_rows = _build_reference(rng)

    _write_fasta(fasta_records, ref_dir / "reference.fasta")
    logger.info("Wrote reference.fasta (%d sequences)", len(fasta_records))

    _write_tsv(
        taxonomy_rows,
        ["accession", "species", "genus", "family", "order", "class"],
        ref_dir / "reference_taxonomy.tsv",
    )
    logger.info("Wrote reference_taxonomy.tsv")

    split_rows = _build_split(taxonomy_rows, rng)
    _write_tsv(split_rows, ["accession", "split"], ref_dir / "split.tsv")
    logger.info("Wrote split.tsv")

    # --- mock/ ---
    from src.simulate.mock_community import make_mock_community

    mock_dir = out_dir / "mock"
    mock_dir.mkdir(parents=True, exist_ok=True)

    make_mock_community(
        reference_dir=ref_dir,
        out_dir=mock_dir,
        n_samples=3,
        species_per_sample=(8, 12),
        include_heldout=True,
        seed=seed,
    )
    logger.info("Done → %s", out_dir)
    return out_dir


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _cli() -> None:
    parser = argparse.ArgumentParser(
        description="Generate synthetic reference + mock community fixtures."
    )
    parser.add_argument("--out", type=Path, required=True, help="Output root directory.")
    parser.add_argument("--seed", type=int, default=0, help="Random seed.")
    args = parser.parse_args()
    make_fixture(args.out, args.seed)


if __name__ == "__main__":
    _cli()
