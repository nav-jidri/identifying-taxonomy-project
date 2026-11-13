"""tests/test_fixture_schema.py

Pytest suite for src.simulate.make_fixture.
Runs on CPU, finishes < 60 s, never touches the network or data/.
"""

from __future__ import annotations

import hashlib
import math
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from src.simulate.make_fixture import (
    make_fixture,
    _richness,
    _shannon,
    _simpson,
)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

FIXTURE_DIR = Path("tests/fixtures")


def _read_fasta(path: Path) -> dict[str, str]:
    records: dict[str, str] = {}
    cur = None
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith(">"):
            cur = line[1:]
        elif cur is not None:
            records[cur] = line.upper()
    return records


def _hash_dir(directory: Path) -> str:
    h = hashlib.sha256()
    for f in sorted(directory.rglob("*")):
        if f.is_file():
            h.update(f.name.encode())
            h.update(f.read_bytes())
    return h.hexdigest()


# ---------------------------------------------------------------------------
# Session fixtures: generate once per test session
# ---------------------------------------------------------------------------

@pytest.fixture(scope="session")
def fixture_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("gen_fixture")
    make_fixture(root, seed=0)
    return root


@pytest.fixture(scope="session")
def ref_fasta(fixture_dir: Path) -> dict[str, str]:
    return _read_fasta(fixture_dir / "reference.fasta")


@pytest.fixture(scope="session")
def tax_df(fixture_dir: Path) -> pd.DataFrame:
    return pd.read_csv(fixture_dir / "reference_taxonomy.tsv", sep="\t", dtype=str).fillna("")


@pytest.fixture(scope="session")
def split_df(fixture_dir: Path) -> pd.DataFrame:
    return pd.read_csv(fixture_dir / "split.tsv", sep="\t", dtype=str).fillna("")


@pytest.fixture(scope="session")
def asv_fasta(fixture_dir: Path) -> dict[str, str]:
    return _read_fasta(fixture_dir / "asv.fasta")


@pytest.fixture(scope="session")
def asv_table_df(fixture_dir: Path) -> pd.DataFrame:
    return pd.read_csv(fixture_dir / "asv_table.tsv", sep="\t", dtype=str).fillna("")


@pytest.fixture(scope="session")
def samples_df(fixture_dir: Path) -> pd.DataFrame:
    return pd.read_csv(fixture_dir / "samples.tsv", sep="\t", dtype=str).fillna("")


@pytest.fixture(scope="session")
def asv_truth_df(fixture_dir: Path) -> pd.DataFrame:
    return pd.read_csv(fixture_dir / "asv_truth.tsv", sep="\t", dtype=str).fillna("")


@pytest.fixture(scope="session")
def div_df(fixture_dir: Path) -> pd.DataFrame:
    return pd.read_csv(fixture_dir / "truth_composition.tsv", sep="\t", dtype=str).fillna("")


# ===========================================================================
# TEST 1: Fixture reference basic counts + format
# ===========================================================================

class TestReferenceFixture:

    def test_species_count(self, tax_df: pd.DataFrame) -> None:
        assert tax_df["species"].nunique() == 36

    def test_sequence_count(self, ref_fasta: dict) -> None:
        assert len(ref_fasta) == 108

    def test_sequence_length(self, ref_fasta: dict) -> None:
        for acc, seq in ref_fasta.items():
            assert len(seq) == 170, f"{acc} has length {len(seq)}"

    def test_sequences_unique(self, ref_fasta: dict) -> None:
        seqs = list(ref_fasta.values())
        assert len(seqs) == len(set(seqs))

    def test_accessions_sequential(self, ref_fasta: dict) -> None:
        accs = sorted(ref_fasta.keys())
        expected = [f"FAKE{i:06d}" for i in range(1, 109)]
        assert accs == expected

    def test_taxonomy_columns(self, tax_df: pd.DataFrame) -> None:
        assert list(tax_df.columns) == ["accession", "species", "genus", "family", "order", "class"]

    def test_order_constant(self, tax_df: pd.DataFrame) -> None:
        assert (tax_df["order"] == "Fakiformes").all()

    def test_class_constant(self, tax_df: pd.DataFrame) -> None:
        assert (tax_df["class"] == "Actinopterygii").all()

    def test_family_names_end_idae(self, tax_df: pd.DataFrame) -> None:
        for fam in tax_df["family"].unique():
            assert fam.endswith("idae"), f"Family {fam!r} does not end with 'idae'"

    def test_species_binomial_no_digits(self, tax_df: pd.DataFrame) -> None:
        for sp in tax_df["species"].unique():
            parts = sp.split(" ")
            assert len(parts) == 2, f"Not a binomial: {sp!r}"
            assert all(p.isalpha() for p in parts), f"Non-alpha in species: {sp!r}"

    def test_every_fasta_has_taxonomy(self, ref_fasta: dict, tax_df: pd.DataFrame) -> None:
        tax_accs = set(tax_df["accession"].tolist())
        for acc in ref_fasta:
            assert acc in tax_accs

    def test_every_fasta_has_split(self, ref_fasta: dict, split_df: pd.DataFrame) -> None:
        split_accs = set(split_df["accession"].tolist())
        for acc in ref_fasta:
            assert acc in split_accs

    def test_no_extra_taxonomy_rows(self, ref_fasta: dict, tax_df: pd.DataFrame) -> None:
        assert len(tax_df) == len(ref_fasta)

    def test_sequences_uppercase_acgtn(self, ref_fasta: dict) -> None:
        allowed = set("ACGTN")
        for acc, seq in ref_fasta.items():
            bad = set(seq) - allowed
            assert not bad, f"{acc} has invalid chars {bad}"


# ===========================================================================
# TEST 2: Split rules
# ===========================================================================

class TestSplitRules:

    def test_split_columns(self, split_df: pd.DataFrame) -> None:
        assert list(split_df.columns) == ["accession", "split"]

    def test_allowed_split_values(self, split_df: pd.DataFrame) -> None:
        allowed = {"train", "val", "test", "heldout"}
        bad = set(split_df["split"]) - allowed
        assert not bad, f"Unexpected split values: {bad}"

    def test_heldout_count(self, split_df: pd.DataFrame, tax_df: pd.DataFrame) -> None:
        heldout_accs = split_df[split_df["split"] == "heldout"]["accession"]
        heldout_species = tax_df[tax_df["accession"].isin(heldout_accs)]["species"].unique()
        assert len(heldout_species) == 5

    def test_heldout_no_other_splits(self, split_df: pd.DataFrame, tax_df: pd.DataFrame) -> None:
        heldout_accs = split_df[split_df["split"] == "heldout"]["accession"].tolist()
        heldout_species = set(tax_df[tax_df["accession"].isin(heldout_accs)]["species"].tolist())
        non_heldout_accs = set(split_df[split_df["split"] != "heldout"]["accession"].tolist())
        non_heldout_sp = set(tax_df[tax_df["accession"].isin(non_heldout_accs)]["species"].tolist())
        assert not (heldout_species & non_heldout_sp)

    def test_non_heldout_has_train_val_test(
        self, split_df: pd.DataFrame, tax_df: pd.DataFrame
    ) -> None:
        heldout_accs = split_df[split_df["split"] == "heldout"]["accession"].tolist()
        heldout_sp = set(tax_df[tax_df["accession"].isin(heldout_accs)]["species"].tolist())
        non_heldout_sp = set(tax_df["species"]) - heldout_sp
        for sp in non_heldout_sp:
            sp_accs = set(tax_df[tax_df["species"] == sp]["accession"].tolist())
            counts = split_df[split_df["accession"].isin(sp_accs)]["split"].value_counts().to_dict()
            assert counts.get("train", 0) == 1, f"{sp}: train={counts.get('train',0)}"
            assert counts.get("val", 0) == 1, f"{sp}: val={counts.get('val',0)}"
            assert counts.get("test", 0) == 1, f"{sp}: test={counts.get('test',0)}"

    def test_heldout_from_genera_with_at_least_2_species(
        self, split_df: pd.DataFrame, tax_df: pd.DataFrame
    ) -> None:
        heldout_accs = split_df[split_df["split"] == "heldout"]["accession"].tolist()
        heldout_sp = set(tax_df[tax_df["accession"].isin(heldout_accs)]["species"].tolist())
        for sp in heldout_sp:
            gen = tax_df[tax_df["species"] == sp]["genus"].iloc[0]
            genus_sps = set(tax_df[tax_df["genus"] == gen]["species"].tolist())
            assert len(genus_sps) >= 2, f"Heldout {sp!r} from genus with only 1 species"

    def test_every_accession_exactly_once_in_split(
        self, split_df: pd.DataFrame, ref_fasta: dict
    ) -> None:
        assert len(split_df) == len(ref_fasta)
        assert split_df["accession"].nunique() == len(ref_fasta)


# ===========================================================================
# TEST 3: Tree structure — Hamming distances
# ===========================================================================

class TestTreeStructure:

    def _hamming(self, a: str, b: str) -> float:
        return sum(x != y for x, y in zip(a, b)) / len(a)

    def test_within_genus_closer_than_between_genera_same_family(
        self, ref_fasta: dict, tax_df: pd.DataFrame
    ) -> None:
        fam = tax_df["family"].unique()[0]
        fam_rows = tax_df[tax_df["family"] == fam]
        genera = fam_rows["genus"].unique().tolist()
        within: list[float] = []
        between: list[float] = []
        for g in genera:
            g_seqs = [ref_fasta[a] for a in fam_rows[fam_rows["genus"] == g]["accession"]]
            for i in range(len(g_seqs)):
                for j in range(i + 1, len(g_seqs)):
                    within.append(self._hamming(g_seqs[i], g_seqs[j]))
        for i, g1 in enumerate(genera):
            for g2 in genera[i + 1:]:
                s1 = [ref_fasta[a] for a in fam_rows[fam_rows["genus"] == g1]["accession"]]
                s2 = [ref_fasta[a] for a in fam_rows[fam_rows["genus"] == g2]["accession"]]
                for a in s1:
                    for b in s2:
                        between.append(self._hamming(a, b))
        assert np.mean(within) < np.mean(between)

    def test_between_genera_same_family_less_than_between_families(
        self, ref_fasta: dict, tax_df: pd.DataFrame
    ) -> None:
        families = tax_df["family"].unique().tolist()
        f1, f2 = families[0], families[1]
        f1_rows = tax_df[tax_df["family"] == f1]
        f2_rows = tax_df[tax_df["family"] == f2]
        g1a, g1b = f1_rows["genus"].unique()[:2]
        s1a = [ref_fasta[a] for a in f1_rows[f1_rows["genus"] == g1a]["accession"]]
        s1b = [ref_fasta[a] for a in f1_rows[f1_rows["genus"] == g1b]["accession"]]
        same_fam = [self._hamming(a, b) for a in s1a for b in s1b]
        s1_all = [ref_fasta[a] for a in f1_rows["accession"]]
        s2_all = [ref_fasta[a] for a in f2_rows["accession"]]
        diff_fam = [self._hamming(a, b) for a in s1_all for b in s2_all]
        assert np.mean(same_fam) < np.mean(diff_fam)


# ===========================================================================
# TEST 4: Mock schema — exact column names, allowed values, types
# ===========================================================================

class TestMockSchema:

    def test_asv_table_columns(self, asv_table_df: pd.DataFrame) -> None:
        assert list(asv_table_df.columns) == ["asv_id", "sample_id", "read_count"]

    def test_samples_columns(self, samples_df: pd.DataFrame) -> None:
        assert list(samples_df.columns) == [
            "sample_id", "latitude", "longitude", "date", "depth_m", "dataset"
        ]

    def test_asv_truth_columns(self, asv_truth_df: pd.DataFrame) -> None:
        assert list(asv_truth_df.columns) == [
            "asv_id", "species", "genus", "family", "in_reference"
        ]

    def test_truth_composition_columns(self, div_df: pd.DataFrame) -> None:
        assert list(div_df.columns) == [
            "sample_id", "method", "mode", "richness", "shannon", "simpson"
        ]

    def test_no_zero_read_count(self, asv_table_df: pd.DataFrame) -> None:
        assert (asv_table_df["read_count"].astype(int) > 0).all()

    def test_dates_parse_as_iso_2023(self, samples_df: pd.DataFrame) -> None:
        from datetime import date as _date
        for d in samples_df["date"]:
            parsed = _date.fromisoformat(d)
            assert parsed.year == 2023

    def test_in_reference_allowed_values(self, asv_truth_df: pd.DataFrame) -> None:
        bad = set(asv_truth_df["in_reference"]) - {"true", "false"}
        assert not bad

    def test_diversity_method_truth(self, div_df: pd.DataFrame) -> None:
        assert (div_df["method"] == "truth").all()

    def test_diversity_mode_hard(self, div_df: pd.DataFrame) -> None:
        assert (div_df["mode"] == "hard").all()

    def test_dataset_mock(self, samples_df: pd.DataFrame) -> None:
        assert (samples_df["dataset"] == "mock").all()


# ===========================================================================
# TEST 5: Integrity – cross-file consistency
# ===========================================================================

class TestIntegrity:

    def test_asv_ids_in_fasta(self, asv_table_df: pd.DataFrame, asv_fasta: dict) -> None:
        for aid in asv_table_df["asv_id"].unique():
            assert aid in asv_fasta

    def test_asv_ids_in_truth(self, asv_table_df: pd.DataFrame, asv_truth_df: pd.DataFrame) -> None:
        truth_ids = set(asv_truth_df["asv_id"].tolist())
        for aid in asv_table_df["asv_id"].unique():
            assert aid in truth_ids

    def test_samples_in_samples_tsv(self, asv_table_df: pd.DataFrame, samples_df: pd.DataFrame) -> None:
        sids = set(samples_df["sample_id"].tolist())
        for sid in asv_table_df["sample_id"].unique():
            assert sid in sids

    def test_samples_in_diversity(self, asv_table_df: pd.DataFrame, div_df: pd.DataFrame) -> None:
        div_sids = set(div_df["sample_id"].tolist())
        for sid in asv_table_df["sample_id"].unique():
            assert sid in div_sids

    def test_fasta_ids_match_truth(self, asv_fasta: dict, asv_truth_df: pd.DataFrame) -> None:
        assert set(asv_fasta.keys()) == set(asv_truth_df["asv_id"].tolist())


# ===========================================================================
# TEST 6: No leakage
# ===========================================================================

class TestNoLeakage:

    def test_no_train_val_seq_used_as_asv(
        self, fixture_dir: Path, asv_fasta: dict, split_df: pd.DataFrame
    ) -> None:
        ref_fasta = _read_fasta(fixture_dir / "reference.fasta")
        train_val_accs = set(
            split_df[split_df["split"].isin(["train", "val"])]["accession"].tolist()
        )
        train_val_seqs = {ref_fasta[a] for a in train_val_accs}
        for aid, seq in asv_fasta.items():
            assert seq not in train_val_seqs, f"{aid} matches a train/val reference sequence"

    def test_heldout_has_in_reference_false(self, asv_truth_df: pd.DataFrame, split_df: pd.DataFrame, tax_df: pd.DataFrame) -> None:
        heldout_accs = split_df[split_df["split"] == "heldout"]["accession"].tolist()
        heldout_sp = set(tax_df[tax_df["accession"].isin(heldout_accs)]["species"].tolist())
        for _, row in asv_truth_df.iterrows():
            if row["species"] in heldout_sp:
                assert row["in_reference"] == "false"
            else:
                assert row["in_reference"] == "true"


# ===========================================================================
# TEST 7: Diversity formulas
# ===========================================================================

class TestDiversityFormulas:

    def test_richness_basic(self) -> None:
        assert _richness([10, 0, 5]) == 2
        assert _richness([1, 1, 1]) == 3
        assert _richness([0]) == 0

    def test_shannon_uniform_two(self) -> None:
        assert abs(_shannon([50, 50]) - math.log(2)) < 1e-9

    def test_shannon_single(self) -> None:
        assert _shannon([100]) == 0.0

    def test_simpson_uniform_two(self) -> None:
        assert abs(_simpson([50, 50]) - 0.5) < 1e-9

    def test_simpson_single(self) -> None:
        assert _simpson([100]) == 0.0

    def test_diversity_matches_recomputed(
        self,
        asv_table_df: pd.DataFrame,
        asv_truth_df: pd.DataFrame,
        div_df: pd.DataFrame,
    ) -> None:
        for _, drow in div_df.iterrows():
            sid = drow["sample_id"]
            joined = asv_table_df[asv_table_df["sample_id"] == sid].merge(
                asv_truth_df[["asv_id", "species"]], on="asv_id"
            )
            sp_counts: dict[str, int] = {}
            for _, r in joined.iterrows():
                sp_counts[r["species"]] = sp_counts.get(r["species"], 0) + int(r["read_count"])
            counts = list(sp_counts.values())
            assert int(drow["richness"]) == _richness(counts)
            assert abs(float(drow["shannon"]) - _shannon(counts)) < 1e-6
            assert abs(float(drow["simpson"]) - _simpson(counts)) < 1e-6


# ===========================================================================
# TEST 8: Reproducibility
# ===========================================================================

class TestReproducibility:

    def test_same_seed_byte_identical(self, tmp_path: Path) -> None:
        r1 = tmp_path / "run1"
        r2 = tmp_path / "run2"
        make_fixture(r1, seed=42)
        make_fixture(r2, seed=42)
        assert _hash_dir(r1) == _hash_dir(r2)

    def test_different_seed_different(self, tmp_path: Path) -> None:
        r1 = tmp_path / "s0"
        r2 = tmp_path / "s1"
        make_fixture(r1, seed=0)
        make_fixture(r2, seed=1)
        assert _hash_dir(r1) != _hash_dir(r2)


# ===========================================================================
# TEST 9: Species-per-sample cap
# ===========================================================================

class TestCap:

    def test_cap_does_not_crash(self, tmp_path: Path) -> None:
        from src.simulate.make_fixture import _build_reference, _build_split, _build_mock_community
        rng = np.random.default_rng(99)
        fasta_records, tax_rows = _build_reference(rng)
        split_rows = _build_split(tax_rows, rng)
        # Request way more species than available
        mock = _build_mock_community(
            fasta_records=fasta_records,
            tax_rows=tax_rows,
            split_rows=split_rows,
            rng=rng,
            n_samples=3,
            species_per_sample=(100, 200),
            include_heldout=True,
        )
        tbl = pd.DataFrame(mock["asv_table_rows"])
        for sid in tbl["sample_id"].unique():
            assert tbl[tbl["sample_id"] == sid]["asv_id"].nunique() >= 2


# ===========================================================================
# TEST 10: Committed fixtures match fresh generation
# ===========================================================================

class TestCommittedFixtures:

    def test_all_files_match_fresh(self, tmp_path: Path) -> None:
        if not (FIXTURE_DIR / "reference.fasta").exists():
            pytest.skip("tests/fixtures not committed yet")
        fresh = tmp_path / "fresh"
        make_fixture(fresh, seed=0)
        for fname in [
            "reference.fasta",
            "reference_taxonomy.tsv",
            "split.tsv",
            "asv.fasta",
            "asv_table.tsv",
            "samples.tsv",
            "asv_truth.tsv",
            "truth_composition.tsv",
        ]:
            committed = (FIXTURE_DIR / fname).read_text(encoding="utf-8")
            generated = (fresh / fname).read_text(encoding="utf-8")
            assert committed == generated, f"{fname} differs from fresh generation"
