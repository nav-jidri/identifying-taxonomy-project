"""src/simulate/make_fixture.py

Generate a fully deterministic synthetic reference fixture (36 species, 108 sequences,
length 170 bp) and a mock community derived from it.

All output is written flat into out_dir/:
    reference.fasta
    reference_taxonomy.tsv
    split.tsv
    asv.fasta
    asv_table.tsv
    samples.tsv
    asv_truth.tsv
    truth_composition.tsv

CLI:
    uv run python -m src.simulate.make_fixture --out tests/fixtures --seed 0
"""

from __future__ import annotations

import argparse
import logging
import math
from datetime import date, timedelta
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

FAMILY_GENUS_RATE = 0.08
GENUS_SPECIES_RATE = 0.03
SPECIES_SEQ_RATE = 0.005
HELDOUT_FRACTION = 0.15

# ---------------------------------------------------------------------------
# Deterministic name vocabulary
# ---------------------------------------------------------------------------

def _make_family_names() -> list[str]:
    return ["Alphidae", "Betidae", "Gammidae"]


def _make_genus_names() -> list[list[str]]:
    prefixes = [
        ["Alphus", "Blephus", "Clephus"],
        ["Deltia", "Epilon", "Fentlia"],
        ["Gammon", "Helmon", "Iambon"],
    ]
    return [list(prefixes[fi]) for fi in range(N_FAMILIES)]


def _make_species_epithets() -> list[str]:
    return ["alba", "nigra", "rubra", "virens"]


# ---------------------------------------------------------------------------
# Sequence helpers
# ---------------------------------------------------------------------------

def _random_seq(rng: np.random.Generator, length: int) -> str:
    return "".join(rng.choice(BASES, size=length))


def _apply_subs(rng: np.random.Generator, seq: str, rate: float) -> str:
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


def _mutate_asv(rng: np.random.Generator, seq: str, n_subs: int) -> str:
    if n_subs == 0:
        return seq
    seq_arr = list(seq)
    n = len(seq_arr)
    positions = rng.choice(n, size=min(n_subs, n), replace=False)
    for pos in positions:
        old = seq_arr[pos]
        candidates = [b for b in BASES if b != old]
        seq_arr[pos] = rng.choice(candidates)
    return "".join(seq_arr)


# ---------------------------------------------------------------------------
# FASTA helpers
# ---------------------------------------------------------------------------

def _read_fasta(path: Path) -> dict[str, str]:
    records: dict[str, str] = {}
    cur: str | None = None
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith(">"):
            cur = line[1:].strip()
        elif cur is not None:
            records[cur] = line.upper()
    return records


def _write_fasta(records: list[tuple[str, str]], path: Path) -> None:
    lines = [f">{acc}\n{seq}" for acc, seq in records]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


# ---------------------------------------------------------------------------
# Diversity helpers (self-contained)
# ---------------------------------------------------------------------------

def _richness(counts: list[int]) -> int:
    return sum(1 for c in counts if c > 0)


def _shannon(counts: list[int]) -> float:
    total = sum(counts)
    if total == 0:
        return 0.0
    result = 0.0
    for c in counts:
        if c > 0:
            p = c / total
            result -= p * math.log(p)
    return result


def _simpson(counts: list[int]) -> float:
    total = sum(counts)
    if total == 0:
        return 0.0
    return 1.0 - sum((c / total) ** 2 for c in counts if c > 0)


# ---------------------------------------------------------------------------
# Part 1: Reference generation
# ---------------------------------------------------------------------------

def _build_reference(
    rng: np.random.Generator,
) -> tuple[list[tuple[str, str]], list[dict]]:
    """Build FASTA records and taxonomy rows for 36 species × 3 seqs = 108 sequences."""
    family_names = _make_family_names()
    genus_names = _make_genus_names()
    epithets = _make_species_epithets()

    all_seqs: set[str] = set()
    fasta_records: list[tuple[str, str]] = []
    tax_rows: list[dict] = []
    acc_counter = 1

    for fi, fam in enumerate(family_names):
        while True:
            fam_root = _random_seq(rng, SEQ_LEN)
            if fam_root not in all_seqs:
                break

        for gi, gen in enumerate(genus_names[fi]):
            while True:
                gen_seq = _apply_subs(rng, fam_root, FAMILY_GENUS_RATE)
                if gen_seq not in all_seqs:
                    break

            for si, epithet in enumerate(epithets):
                binomial = f"{gen} {epithet}"
                while True:
                    sp_seq = _apply_subs(rng, gen_seq, GENUS_SPECIES_RATE)
                    if sp_seq not in all_seqs:
                        break

                for _ in range(N_SEQS_PER_SPECIES):
                    while True:
                        seq = _apply_subs(rng, sp_seq, SPECIES_SEQ_RATE)
                        if seq not in all_seqs:
                            break
                    all_seqs.add(seq)
                    acc = f"FAKE{acc_counter:06d}"
                    acc_counter += 1
                    fasta_records.append((acc, seq))
                    tax_rows.append({
                        "accession": acc,
                        "species": binomial,
                        "genus": gen,
                        "family": fam,
                        "order": ORDER_NAME,
                        "class": CLASS_NAME,
                    })

    return fasta_records, tax_rows


# ---------------------------------------------------------------------------
# Part 1b: Split generation (T10 rules, re-implemented)
# ---------------------------------------------------------------------------

def _build_split(
    tax_rows: list[dict],
    rng: np.random.Generator,
) -> list[dict]:
    """Assign train/val/test/heldout to every accession."""
    sp_to_accs: dict[str, list[str]] = {}
    gen_to_species: dict[str, set[str]] = {}
    for row in tax_rows:
        sp = row["species"]
        gen = row["genus"]
        sp_to_accs.setdefault(sp, []).append(row["accession"])
        gen_to_species.setdefault(gen, set()).add(sp)

    gen_to_sp_list: dict[str, list[str]] = {
        g: sorted(sps) for g, sps in gen_to_species.items()
    }
    all_species = sorted(sp_to_accs.keys())
    n_heldout = round(HELDOUT_FRACTION * len(all_species))  # 5

    # Eligible species = from genera with >= 2 species
    eligible: list[str] = []
    for gen, sps in gen_to_sp_list.items():
        if len(sps) >= 2:
            eligible.extend(sps)
    eligible = sorted(eligible)

    inner_rng = np.random.default_rng(int(rng.integers(0, 2**31)))
    heldout = set(inner_rng.choice(eligible, size=n_heldout, replace=False).tolist())

    split_rows: list[dict] = []
    for sp in all_species:
        accs = list(sp_to_accs[sp])
        if sp in heldout:
            for acc in accs:
                split_rows.append({"accession": acc, "split": "heldout"})
        else:
            indices = list(range(len(accs)))
            inner_rng.shuffle(indices)
            for idx, label in zip(indices, ["test", "val", "train"]):
                split_rows.append({"accession": accs[idx], "split": label})

    return split_rows


# ---------------------------------------------------------------------------
# Part 2: Mock community generation
# ---------------------------------------------------------------------------

def _build_mock_community(
    fasta_records: list[tuple[str, str]],
    tax_rows: list[dict],
    split_rows: list[dict],
    rng: np.random.Generator,
    n_samples: int = 3,
    species_per_sample: tuple[int, int] = (8, 12),
    include_heldout: bool = True,
    total_reads: int = 20_000,
) -> dict[str, object]:
    """
    Returns a dict with keys:
        asv_records: list[(asv_id, seq)]
        asv_table_rows: list[dict]  columns: asv_id, sample_id, read_count
        sample_rows:    list[dict]  columns: sample_id, latitude, longitude, date, depth_m, dataset
        truth_rows:     list[dict]  columns: asv_id, species, genus, family, in_reference
        diversity_rows: list[dict]  columns: sample_id, method, mode, richness, shannon, simpson
    """
    # Build quick lookups
    ref_seqs: dict[str, str] = {acc: seq for acc, seq in fasta_records}

    # Merge taxonomy + split
    sp_meta: dict[str, dict] = {}  # species -> {genus, family}
    acc_to_sp: dict[str, str] = {}
    for row in tax_rows:
        acc_to_sp[row["accession"]] = row["species"]
        sp_meta[row["species"]] = {"genus": row["genus"], "family": row["family"]}

    acc_to_split: dict[str, str] = {r["accession"]: r["split"] for r in split_rows}

    # Candidate accessions = test + heldout only
    test_sp_to_accs: dict[str, list[str]] = {}
    heldout_sp_to_accs: dict[str, list[str]] = {}
    for acc, split in acc_to_split.items():
        sp = acc_to_sp[acc]
        if split == "test":
            test_sp_to_accs.setdefault(sp, []).append(acc)
        elif split == "heldout":
            heldout_sp_to_accs.setdefault(sp, []).append(acc)

    test_species = sorted(test_sp_to_accs.keys())
    heldout_species = sorted(heldout_sp_to_accs.keys())

    logger.info(
        "Mock candidates: %d test species, %d heldout species",
        len(test_species), len(heldout_species),
    )

    # ASV registry (global across samples)
    asv_seq_to_id: dict[str, str] = {}
    asv_meta: dict[str, tuple[str, str, str, str]] = {}  # asv_id -> (sp, gen, fam, in_ref)
    asv_counter = [0]

    def _get_or_create_asv(seq: str, sp: str, gen: str, fam: str, in_ref: str) -> str:
        if seq in asv_seq_to_id:
            return asv_seq_to_id[seq]
        asv_counter[0] += 1
        aid = f"asv_{asv_counter[0]:06d}"
        asv_seq_to_id[seq] = aid
        asv_meta[aid] = (sp, gen, fam, in_ref)
        return aid

    sps_lo, sps_hi = species_per_sample
    asv_table_rows: list[dict] = []
    sample_rows: list[dict] = []
    diversity_rows: list[dict] = []

    available_total = len(test_species) + (len(heldout_species) if include_heldout else 0)

    for s_idx in range(n_samples):
        sample_id = f"mock_S{s_idx + 1:02d}"
        logger.info("Generating %s …", sample_id)

        # Species selection
        n_sp = int(rng.integers(sps_lo, sps_hi + 1))
        n_sp = min(n_sp, available_total)
        n_sp = max(n_sp, 2)

        if include_heldout and heldout_species:
            n_heldout_sp = max(1, round(0.15 * n_sp))
            n_heldout_sp = min(n_heldout_sp, len(heldout_species))
            n_test_sp = min(n_sp - n_heldout_sp, len(test_species))
            n_sp = n_test_sp + n_heldout_sp
        else:
            n_heldout_sp = 0
            n_test_sp = min(n_sp, len(test_species))
            n_sp = n_test_sp

        chosen_test = rng.choice(test_species, size=n_test_sp, replace=False).tolist() if n_test_sp > 0 else []
        chosen_heldout = rng.choice(heldout_species, size=n_heldout_sp, replace=False).tolist() if n_heldout_sp > 0 else []
        chosen_species = sorted(chosen_test + chosen_heldout)

        # Abundances
        props = rng.dirichlet(np.full(len(chosen_species), 0.5))
        raw_counts = (props * total_reads).round().astype(int)
        paired = [(sp, int(c)) for sp, c in zip(chosen_species, raw_counts) if c > 0]
        if len(paired) < 2:
            order = np.argsort(-props)
            paired = [(chosen_species[i], max(1, int(props[i] * total_reads))) for i in order[:2]]

        # ASV sequences
        sample_asv: list[tuple[str, int]] = []
        for sp, count in paired:
            is_heldout = sp in heldout_sp_to_accs
            in_ref_str = "false" if is_heldout else "true"
            meta = sp_meta[sp]
            gen, fam = meta["genus"], meta["family"]
            pool = heldout_sp_to_accs[sp] if is_heldout else test_sp_to_accs[sp]
            src_acc = rng.choice(sorted(pool))
            src_seq = ref_seqs[src_acc]

            for _attempt in range(20):
                n_subs = int(rng.integers(0, 3))
                mutated = _mutate_asv(rng, src_seq, n_subs)
                if mutated in asv_seq_to_id:
                    existing_id = asv_seq_to_id[mutated]
                    existing_sp = asv_meta[existing_id][0]
                    if existing_sp != sp:
                        continue
                break

            aid = _get_or_create_asv(mutated, sp, gen, fam, in_ref_str)
            sample_asv.append((aid, count))

        for aid, count in sample_asv:
            asv_table_rows.append({"asv_id": aid, "sample_id": sample_id, "read_count": count})

        # Sample metadata
        lat = round(float(rng.uniform(10.0, 25.0)), 3)
        lon = round(float(rng.uniform(-85.0, -60.0)), 3)
        day = int(rng.integers(1, 366))
        sample_date = (date(2023, 1, 1) + timedelta(days=day - 1)).isoformat()
        depth = round(float(rng.uniform(1.0, 30.0)), 1)
        sample_rows.append({
            "sample_id": sample_id,
            "latitude": f"{lat:.3f}",
            "longitude": f"{lon:.3f}",
            "date": sample_date,
            "depth_m": f"{depth:.1f}",
            "dataset": "mock",
        })

        # Diversity (by species, summing ASVs of same species)
        sp_counts: dict[str, int] = {}
        for aid, c in sample_asv:
            sp = asv_meta[aid][0]
            sp_counts[sp] = sp_counts.get(sp, 0) + c
        cnt_list = list(sp_counts.values())
        diversity_rows.append({
            "sample_id": sample_id,
            "method": "truth",
            "mode": "hard",
            "richness": _richness(cnt_list),
            "shannon": round(_shannon(cnt_list), 10),
            "simpson": round(_simpson(cnt_list), 10),
        })

    # Build asv_records in id order
    asv_records = sorted(
        [(aid, seq) for seq, aid in asv_seq_to_id.items()],
        key=lambda x: x[0],
    )

    # Build truth rows
    truth_rows = []
    for aid, (sp, gen, fam, in_ref) in sorted(asv_meta.items()):
        truth_rows.append({
            "asv_id": aid,
            "species": sp,
            "genus": gen,
            "family": fam,
            "in_reference": in_ref,
        })

    return {
        "asv_records": asv_records,
        "asv_table_rows": asv_table_rows,
        "sample_rows": sample_rows,
        "truth_rows": truth_rows,
        "diversity_rows": diversity_rows,
    }


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def make_fixture(out_dir: Path, seed: int = 0) -> Path:
    """Generate all fixture files flat in out_dir.  Returns out_dir."""
    logging.basicConfig(level=logging.INFO)
    logger.info("make_fixture seed=%d out_dir=%s", seed, out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    rng = np.random.default_rng(seed)

    # --- Part 1: Reference ---
    logger.info("Building reference sequences …")
    fasta_records, tax_rows = _build_reference(rng)
    _write_fasta(fasta_records, out_dir / "reference.fasta")
    logger.info("Wrote reference.fasta (%d sequences)", len(fasta_records))

    tax_df = pd.DataFrame(tax_rows, columns=["accession", "species", "genus", "family", "order", "class"])
    tax_df.to_csv(out_dir / "reference_taxonomy.tsv", sep="\t", index=False, lineterminator="\n")
    logger.info("Wrote reference_taxonomy.tsv")

    split_rows = _build_split(tax_rows, rng)
    split_df = pd.DataFrame(split_rows, columns=["accession", "split"])
    split_df.to_csv(out_dir / "split.tsv", sep="\t", index=False, lineterminator="\n")
    logger.info("Wrote split.tsv")

    # --- Part 2: Mock community ---
    logger.info("Building mock community …")
    mock = _build_mock_community(
        fasta_records=fasta_records,
        tax_rows=tax_rows,
        split_rows=split_rows,
        rng=rng,
        n_samples=3,
        species_per_sample=(8, 12),
        include_heldout=True,
        total_reads=20_000,
    )

    _write_fasta(mock["asv_records"], out_dir / "asv.fasta")

    asv_tbl = pd.DataFrame(mock["asv_table_rows"], columns=["asv_id", "sample_id", "read_count"])
    asv_tbl["read_count"] = asv_tbl["read_count"].astype(int)
    asv_tbl.to_csv(out_dir / "asv_table.tsv", sep="\t", index=False, lineterminator="\n")

    smp = pd.DataFrame(
        mock["sample_rows"],
        columns=["sample_id", "latitude", "longitude", "date", "depth_m", "dataset"],
    )
    smp.to_csv(out_dir / "samples.tsv", sep="\t", index=False, lineterminator="\n")

    truth = pd.DataFrame(
        mock["truth_rows"],
        columns=["asv_id", "species", "genus", "family", "in_reference"],
    )
    truth.to_csv(out_dir / "asv_truth.tsv", sep="\t", index=False, lineterminator="\n")

    div = pd.DataFrame(
        mock["diversity_rows"],
        columns=["sample_id", "method", "mode", "richness", "shannon", "simpson"],
    )
    div.to_csv(out_dir / "truth_composition.tsv", sep="\t", index=False, lineterminator="\n")

    logger.info("Done → %s", out_dir)
    return out_dir


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _cli() -> None:
    parser = argparse.ArgumentParser(
        description="Generate synthetic reference + mock community fixtures."
    )
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args()
    make_fixture(args.out, args.seed)


if __name__ == "__main__":
    _cli()
