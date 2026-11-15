"""src/simulate/mock_community.py

Generate simulated mock communities from a synthetic (or real) reference directory.

CLI:
    uv run python -m src.simulate.mock_community \\
        --reference-dir tests/fixtures/reference \\
        --out tests/fixtures/mock \\
        --n-samples 10 --species-per-sample 15-40 \\
        --include-heldout true --seed 0 --total-reads 20000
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

BASES = list("ACGT")


# ---------------------------------------------------------------------------
# Diversity helpers (self-contained, do NOT import src.diversity)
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
# FASTA helpers
# ---------------------------------------------------------------------------

def _read_fasta(path: Path) -> dict[str, str]:
    """Return {header: sequence} mapping."""
    records: dict[str, str] = {}
    current_header: str | None = None
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith(">"):
            current_header = line[1:].strip()
        else:
            if current_header is not None:
                records[current_header] = line.upper()
    return records


# ---------------------------------------------------------------------------
# Point mutation helper
# ---------------------------------------------------------------------------

def _mutate(rng: np.random.Generator, seq: str, n_subs: int) -> str:
    """Apply exactly n_subs substitutions that change the base."""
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
# Public API
# ---------------------------------------------------------------------------

def make_mock_community(
    reference_dir: Path,
    out_dir: Path,
    n_samples: int = 10,
    species_per_sample: tuple[int, int] = (15, 40),
    include_heldout: bool = True,
    seed: int = 0,
    total_reads: int = 20_000,
    asvs_per_species: tuple[int, int] = (1, 1),
) -> Path:
    """Generate mock community files in out_dir.  Returns out_dir.

    asvs_per_species=(MIN, MAX): each species gets k ~ U[MIN, MAX] ASVs. With k > 1 every ASV is a distinct
    variant (1-3 substitutions) of one of the species' test/heldout sequences and the species' reads are
    split between them (1 + multinomial with Dirichlet proportions). (1, 1) keeps the original behaviour
    (one ASV per species, 0-2 substitutions, identical random stream).
    """
    logging.basicConfig(level=logging.INFO)
    logger.info(
        "make_mock_community seed=%d n_samples=%d sps=%s include_heldout=%s",
        seed, n_samples, species_per_sample, include_heldout,
    )

    rng = np.random.default_rng(seed)
    out_dir.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------
    # Load reference
    # ------------------------------------------------------------------
    tax_df = pd.read_csv(
        reference_dir / "reference_taxonomy.tsv", sep="\t", dtype=str
    ).fillna("")
    split_df = pd.read_csv(
        reference_dir / "split.tsv", sep="\t", dtype=str
    ).fillna("")
    ref_seqs = _read_fasta(reference_dir / "reference.fasta")

    merged = tax_df.merge(split_df, on="accession")

    # Candidate accessions = test + heldout only (never train / val)
    candidate_df = merged[merged["split"].isin(["test", "heldout"])].copy()

    test_df = candidate_df[candidate_df["split"] == "test"]
    heldout_df = candidate_df[candidate_df["split"] == "heldout"]

    test_species = sorted(test_df["species"].unique().tolist())
    heldout_species = sorted(heldout_df["species"].unique().tolist())

    logger.info(
        "Candidates: %d test species, %d heldout species",
        len(test_species), len(heldout_species),
    )

    # ------------------------------------------------------------------
    # ASV registry (global across samples)
    # ------------------------------------------------------------------
    asv_seq_to_id: dict[str, str] = {}
    asv_counter = [0]
    # Map asv_id -> (species, genus, family, in_reference_str)
    asv_meta: dict[str, tuple[str, str, str, str]] = {}

    def _get_or_create_asv(seq: str, sp: str, gen: str, fam: str, in_ref: str) -> str:
        if seq in asv_seq_to_id:
            return asv_seq_to_id[seq]
        asv_counter[0] += 1
        asv_id = f"asv_{asv_counter[0]:06d}"
        asv_seq_to_id[seq] = asv_id
        asv_meta[asv_id] = (sp, gen, fam, in_ref)
        return asv_id

    # ------------------------------------------------------------------
    # Generate samples
    # ------------------------------------------------------------------
    sps_lo, sps_hi = species_per_sample
    asv_lo, asv_hi = asvs_per_species
    if not 1 <= asv_lo <= asv_hi:
        raise ValueError(f"asvs_per_species must satisfy 1 <= MIN <= MAX, got {asvs_per_species}")

    asv_table_rows: list[dict] = []
    sample_rows: list[dict] = []
    diversity_rows: list[dict] = []

    # Pre-build species -> accessions maps for fast lookup
    sp_to_test_accs: dict[str, list[str]] = {}
    for sp in test_species:
        sp_to_test_accs[sp] = sorted(test_df[test_df["species"] == sp]["accession"].tolist())
    sp_to_heldout_accs: dict[str, list[str]] = {}
    for sp in heldout_species:
        sp_to_heldout_accs[sp] = sorted(heldout_df[heldout_df["species"] == sp]["accession"].tolist())

    # Build quick lookup sp -> (genus, family)
    sp_meta: dict[str, tuple[str, str]] = {}
    for _, row in merged.drop_duplicates("species").iterrows():
        sp_meta[row["species"]] = (row["genus"], row["family"])

    # Set of all reference sequences (for collision check)
    all_ref_seqs: set[str] = set(ref_seqs.values())

    available_total = len(test_species) + (len(heldout_species) if include_heldout else 0)

    for s_idx in range(n_samples):
        sample_id = f"mock_S{s_idx + 1:02d}"
        logger.info("Generating %s …", sample_id)

        # ------ species selection ------
        n_sp = int(rng.integers(sps_lo, sps_hi + 1))
        n_sp = min(n_sp, available_total)
        n_sp = max(n_sp, 2)

        if include_heldout and heldout_species:
            n_heldout_sp = max(1, round(0.15 * n_sp))
            n_heldout_sp = min(n_heldout_sp, len(heldout_species))
            n_test_sp = n_sp - n_heldout_sp
            n_test_sp = min(n_test_sp, len(test_species))
            n_sp = n_test_sp + n_heldout_sp
        else:
            n_heldout_sp = 0
            n_test_sp = min(n_sp, len(test_species))
            n_sp = n_test_sp

        chosen_test = rng.choice(
            test_species, size=n_test_sp, replace=False
        ).tolist() if n_test_sp > 0 else []
        chosen_heldout = rng.choice(
            heldout_species, size=n_heldout_sp, replace=False
        ).tolist() if n_heldout_sp > 0 else []
        chosen_species = sorted(chosen_test + chosen_heldout)

        # ------ abundances ------
        alpha_dirichlet = np.full(len(chosen_species), 0.5)
        props = rng.dirichlet(alpha_dirichlet)
        raw_counts = (props * total_reads).round().astype(int)
        paired = [(sp, int(c)) for sp, c in zip(chosen_species, raw_counts) if c > 0]
        if len(paired) < 2:
            order = np.argsort(-props)
            paired = [(chosen_species[i], max(1, int(props[i] * total_reads))) for i in order[:2]]

        # ------ ASV sequences ------
        sample_asv_rows: list[tuple[str, int]] = []
        for sp, count in paired:
            is_heldout = sp in heldout_species
            in_ref_str = "false" if is_heldout else "true"
            gen, fam = sp_meta[sp]

            src_pool = sp_to_heldout_accs[sp] if is_heldout else sp_to_test_accs[sp]
            k = int(rng.integers(asv_lo, asv_hi + 1)) if asv_hi > asv_lo else asv_lo

            if k == 1:
                src_seq = ref_seqs[rng.choice(src_pool)]
                for _attempt in range(20):
                    n_subs = int(rng.integers(0, 3))  # 0, 1, or 2
                    mutated = _mutate(rng, src_seq, n_subs)
                    if mutated in asv_seq_to_id:
                        existing_id = asv_seq_to_id[mutated]
                        existing_sp = asv_meta[existing_id][0]
                        if existing_sp != sp:
                            continue
                    break
                asv_id = _get_or_create_asv(mutated, sp, gen, fam, in_ref_str)
                sample_asv_rows.append((asv_id, count))
                continue

            variants: list[str] = []
            for _ in range(min(k, count)):
                for _attempt in range(20):
                    mutated = _mutate(rng, ref_seqs[rng.choice(src_pool)], int(rng.integers(1, 4)))
                    owner = asv_seq_to_id.get(mutated)
                    if mutated in variants or (owner is not None and asv_meta[owner][0] != sp):
                        continue
                    variants.append(mutated)
                    break
            if not variants:  # every attempt collided: fall back to the unmutated sequence
                variants = [ref_seqs[rng.choice(src_pool)]]
            shares = 1 + rng.multinomial(count - len(variants), rng.dirichlet(np.ones(len(variants))))
            for seq, c in zip(variants, shares):
                sample_asv_rows.append((_get_or_create_asv(seq, sp, gen, fam, in_ref_str), int(c)))

        for asv_id, count in sample_asv_rows:
            asv_table_rows.append({
                "asv_id": asv_id,
                "sample_id": sample_id,
                "read_count": count,
            })

        # ------ sample metadata ------
        lat = round(float(rng.uniform(10.0, 25.0)), 3)
        lon = round(float(rng.uniform(-85.0, -60.0)), 3)
        day_of_year = int(rng.integers(1, 366))
        sample_date = (date(2023, 1, 1) + timedelta(days=day_of_year - 1)).isoformat()
        depth_m = round(float(rng.uniform(1.0, 30.0)), 1)
        sample_rows.append({
            "sample_id": sample_id,
            "latitude": f"{lat:.3f}",
            "longitude": f"{lon:.3f}",
            "date": sample_date,
            "depth_m": f"{depth_m:.1f}",
            "dataset": "mock",
        })

        # ------ diversity truth ------
        sp_counts: dict[str, int] = {}
        for asv_id, c in sample_asv_rows:
            sp = asv_meta[asv_id][0]
            sp_counts[sp] = sp_counts.get(sp, 0) + c
        sp_count_list = list(sp_counts.values())

        diversity_rows.append({
            "sample_id": sample_id,
            "method": "truth",
            "mode": "hard",
            "richness": _richness(sp_count_list),
            "shannon": round(_shannon(sp_count_list), 10),
            "simpson": round(_simpson(sp_count_list), 10),
        })

    # ------------------------------------------------------------------
    # Write outputs
    # ------------------------------------------------------------------
    # asv.fasta
    fasta_lines = []
    for seq, asv_id in sorted(asv_seq_to_id.items(), key=lambda kv: kv[1]):
        fasta_lines.append(f">{asv_id}\n{seq}")
    (out_dir / "asv.fasta").write_text("\n".join(fasta_lines) + "\n", encoding="utf-8")

    # asv_table.tsv
    asv_table_df = pd.DataFrame(
        asv_table_rows, columns=["asv_id", "sample_id", "read_count"]
    )
    asv_table_df["read_count"] = asv_table_df["read_count"].astype(int)
    asv_table_df.to_csv(out_dir / "asv_table.tsv", sep="\t", index=False, lineterminator="\n")

    # samples.tsv
    samples_df = pd.DataFrame(
        sample_rows,
        columns=["sample_id", "latitude", "longitude", "date", "depth_m", "dataset"],
    )
    samples_df.to_csv(out_dir / "samples.tsv", sep="\t", index=False, lineterminator="\n")

    # truth.tsv
    truth_rows = []
    for asv_id, (sp, gen, fam, in_ref) in sorted(asv_meta.items()):
        truth_rows.append({
            "asv_id": asv_id,
            "species": sp,
            "genus": gen,
            "family": fam,
            "in_reference": in_ref,
        })
    truth_df = pd.DataFrame(
        truth_rows, columns=["asv_id", "species", "genus", "family", "in_reference"]
    )
    truth_df.to_csv(out_dir / "truth.tsv", sep="\t", index=False, lineterminator="\n")

    # diversity_truth.tsv
    div_df = pd.DataFrame(
        diversity_rows,
        columns=["sample_id", "method", "mode", "richness", "shannon", "simpson"],
    )
    div_df.to_csv(
        out_dir / "diversity_truth.tsv", sep="\t", index=False, lineterminator="\n"
    )

    logger.info(
        "mock community written to %s (%d ASVs, %d samples)",
        out_dir, len(asv_seq_to_id), n_samples,
    )
    return out_dir


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _parse_species_per_sample(value: str) -> tuple[int, int]:
    if "-" in value:
        lo, hi = value.split("-", 1)
        return int(lo), int(hi)
    v = int(value)
    return v, v


def _cli() -> None:
    parser = argparse.ArgumentParser(description="Generate mock communities.")
    parser.add_argument("--reference-dir", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--n-samples", type=int, default=10)
    parser.add_argument("--species-per-sample", type=str, default="15-40")
    parser.add_argument("--include-heldout", type=lambda x: x.lower() == "true", default=True)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--total-reads", type=int, default=20_000)
    parser.add_argument("--asvs-per-species", type=int, nargs=2, default=[1, 1], metavar=("MIN", "MAX"))
    args = parser.parse_args()
    make_mock_community(
        reference_dir=args.reference_dir,
        out_dir=args.out,
        n_samples=args.n_samples,
        species_per_sample=_parse_species_per_sample(args.species_per_sample),
        include_heldout=args.include_heldout,
        seed=args.seed,
        total_reads=args.total_reads,
        asvs_per_species=tuple(args.asvs_per_species),
    )


if __name__ == "__main__":
    _cli()
