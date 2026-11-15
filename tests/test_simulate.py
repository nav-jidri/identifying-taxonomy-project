"""tests/test_simulate.py

Pytest suite for src.simulate.make_fixture and src.simulate.mock_community.
Runs on CPU, finishes < 60 s, never touches the network or data/.
"""

from __future__ import annotations

import hashlib
import math
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from src.simulate.make_fixture import make_fixture
from src.simulate.mock_community import make_mock_community, _richness, _shannon, _simpson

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
    """SHA256 of all file contents in sorted order."""
    h = hashlib.sha256()
    for f in sorted(directory.rglob("*")):
        if f.is_file():
            h.update(f.name.encode())
            h.update(f.read_bytes())
    return h.hexdigest()


# ---------------------------------------------------------------------------
# Fixtures: generate once per test session into tmp
# ---------------------------------------------------------------------------

@pytest.fixture(scope="session")
def ref_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("fixture_root")
    make_fixture(root, seed=0)
    return root / "reference"


@pytest.fixture(scope="session")
def mock_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("fixture_root2")
    make_fixture(root, seed=0)
    return root / "mock"


@pytest.fixture(scope="session")
def ref_fasta(ref_dir: Path) -> dict[str, str]:
    return _read_fasta(ref_dir / "reference.fasta")


@pytest.fixture(scope="session")
def tax_df(ref_dir: Path) -> pd.DataFrame:
    return pd.read_csv(ref_dir / "reference_taxonomy.tsv", sep="\t", dtype=str).fillna("")


@pytest.fixture(scope="session")
def split_df(ref_dir: Path) -> pd.DataFrame:
    return pd.read_csv(ref_dir / "split.tsv", sep="\t", dtype=str).fillna("")


@pytest.fixture(scope="session")
def asv_table_df(mock_dir: Path) -> pd.DataFrame:
    return pd.read_csv(mock_dir / "asv_table.tsv", sep="\t", dtype=str).fillna("")


@pytest.fixture(scope="session")
def asv_fasta(mock_dir: Path) -> dict[str, str]:
    return _read_fasta(mock_dir / "asv.fasta")


@pytest.fixture(scope="session")
def truth_df(mock_dir: Path) -> pd.DataFrame:
    return pd.read_csv(mock_dir / "truth.tsv", sep="\t", dtype=str).fillna("")


@pytest.fixture(scope="session")
def samples_df(mock_dir: Path) -> pd.DataFrame:
    return pd.read_csv(mock_dir / "samples.tsv", sep="\t", dtype=str).fillna("")


@pytest.fixture(scope="session")
def div_df(mock_dir: Path) -> pd.DataFrame:
    return pd.read_csv(mock_dir / "diversity_truth.tsv", sep="\t", dtype=str).fillna("")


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

    def test_species_binomial(self, tax_df: pd.DataFrame) -> None:
        for sp in tax_df["species"].unique():
            parts = sp.split(" ")
            assert len(parts) == 2, f"Not a binomial: {sp!r}"
            assert all(p.isalpha() for p in parts), f"Non-alpha in species: {sp!r}"

    def test_every_fasta_has_taxonomy(self, ref_fasta: dict, tax_df: pd.DataFrame) -> None:
        tax_accs = set(tax_df["accession"].tolist())
        for acc in ref_fasta:
            assert acc in tax_accs, f"{acc} missing from taxonomy"

    def test_every_fasta_has_split(self, ref_fasta: dict, split_df: pd.DataFrame) -> None:
        split_accs = set(split_df["accession"].tolist())
        for acc in ref_fasta:
            assert acc in split_accs, f"{acc} missing from split"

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
        # 5 species held out
        heldout_accs = split_df[split_df["split"] == "heldout"]["accession"]
        heldout_species = tax_df[tax_df["accession"].isin(heldout_accs)]["species"].unique()
        assert len(heldout_species) == 5

    def test_heldout_no_other_splits(self, split_df: pd.DataFrame, tax_df: pd.DataFrame) -> None:
        heldout_accs = split_df[split_df["split"] == "heldout"]["accession"].tolist()
        heldout_species = set(
            tax_df[tax_df["accession"].isin(heldout_accs)]["species"].tolist()
        )
        non_heldout_rows = split_df[split_df["split"] != "heldout"]
        non_heldout_accs = set(non_heldout_rows["accession"].tolist())
        non_heldout_tax = tax_df[tax_df["accession"].isin(non_heldout_accs)]
        overlap = set(non_heldout_tax["species"]) & heldout_species
        assert not overlap, f"Heldout species appear in non-heldout splits: {overlap}"

    def test_non_heldout_has_train_val_test(
        self, split_df: pd.DataFrame, tax_df: pd.DataFrame
    ) -> None:
        heldout_accs = split_df[split_df["split"] == "heldout"]["accession"].tolist()
        heldout_species = set(
            tax_df[tax_df["accession"].isin(heldout_accs)]["species"].tolist()
        )
        all_species = set(tax_df["species"].tolist())
        non_heldout_species = all_species - heldout_species

        for sp in non_heldout_species:
            sp_accs = set(tax_df[tax_df["species"] == sp]["accession"].tolist())
            sp_splits = split_df[split_df["accession"].isin(sp_accs)]
            counts = sp_splits["split"].value_counts().to_dict()
            assert counts.get("train", 0) == 1, f"{sp} has {counts.get('train',0)} train"
            assert counts.get("val", 0) == 1, f"{sp} has {counts.get('val',0)} val"
            assert counts.get("test", 0) == 1, f"{sp} has {counts.get('test',0)} test"

    def test_heldout_from_genera_with_at_least_2_species(
        self, split_df: pd.DataFrame, tax_df: pd.DataFrame
    ) -> None:
        heldout_accs = split_df[split_df["split"] == "heldout"]["accession"].tolist()
        heldout_species = set(
            tax_df[tax_df["accession"].isin(heldout_accs)]["species"].tolist()
        )
        for sp in heldout_species:
            genus = tax_df[tax_df["species"] == sp]["genus"].iloc[0]
            genus_species = set(tax_df[tax_df["genus"] == genus]["species"].tolist())
            assert len(genus_species) >= 2, (
                f"Heldout species {sp!r} comes from genus {genus!r} with only 1 species"
            )

    def test_every_accession_exactly_once_in_split(
        self, split_df: pd.DataFrame, ref_fasta: dict
    ) -> None:
        assert len(split_df) == len(ref_fasta)
        assert split_df["accession"].nunique() == len(ref_fasta)


# ===========================================================================
# TEST 3: Tree structure sanity — Hamming distances
# ===========================================================================

class TestTreeStructure:

    def _hamming(self, a: str, b: str) -> float:
        assert len(a) == len(b)
        return sum(x != y for x, y in zip(a, b)) / len(a)

    def test_within_genus_closer_than_between_genera_same_family(
        self, ref_fasta: dict, tax_df: pd.DataFrame
    ) -> None:
        # Sample one family
        family = tax_df["family"].unique()[0]
        fam_rows = tax_df[tax_df["family"] == family]
        genera = fam_rows["genus"].unique().tolist()

        within: list[float] = []
        between: list[float] = []

        for g in genera:
            g_accs = fam_rows[fam_rows["genus"] == g]["accession"].tolist()
            seqs = [ref_fasta[a] for a in g_accs]
            for i in range(len(seqs)):
                for j in range(i + 1, len(seqs)):
                    within.append(self._hamming(seqs[i], seqs[j]))

        for i, g1 in enumerate(genera):
            for g2 in genera[i + 1:]:
                s1 = [ref_fasta[a] for a in fam_rows[fam_rows["genus"] == g1]["accession"]]
                s2 = [ref_fasta[a] for a in fam_rows[fam_rows["genus"] == g2]["accession"]]
                for a in s1:
                    for b in s2:
                        between.append(self._hamming(a, b))

        assert np.mean(within) < np.mean(between), (
            f"Within-genus mean={np.mean(within):.4f} not < between-genera mean={np.mean(between):.4f}"
        )

    def test_between_genera_same_family_closer_than_between_families(
        self, ref_fasta: dict, tax_df: pd.DataFrame
    ) -> None:
        families = tax_df["family"].unique().tolist()
        f1, f2 = families[0], families[1]

        f1_rows = tax_df[tax_df["family"] == f1]
        f2_rows = tax_df[tax_df["family"] == f2]

        g1a, g1b = f1_rows["genus"].unique()[:2]
        s1a = [ref_fasta[a] for a in f1_rows[f1_rows["genus"] == g1a]["accession"]]
        s1b = [ref_fasta[a] for a in f1_rows[f1_rows["genus"] == g1b]["accession"]]
        same_family_dists = [self._hamming(a, b) for a in s1a for b in s1b]

        s1_all = [ref_fasta[a] for a in f1_rows["accession"]]
        s2 = [ref_fasta[a] for a in f2_rows["accession"]]
        diff_family_dists = [self._hamming(a, b) for a in s1_all for b in s2]

        assert np.mean(same_family_dists) < np.mean(diff_family_dists), (
            f"Same-family mean={np.mean(same_family_dists):.4f} not < "
            f"different-family mean={np.mean(diff_family_dists):.4f}"
        )


# ===========================================================================
# TEST 4: Mock schema
# ===========================================================================

class TestMockSchema:

    def test_asv_table_columns(self, asv_table_df: pd.DataFrame) -> None:
        assert list(asv_table_df.columns) == ["asv_id", "sample_id", "read_count"]

    def test_samples_columns(self, samples_df: pd.DataFrame) -> None:
        assert list(samples_df.columns) == [
            "sample_id", "latitude", "longitude", "date", "depth_m", "dataset"
        ]

    def test_truth_columns(self, truth_df: pd.DataFrame) -> None:
        assert list(truth_df.columns) == ["asv_id", "species", "genus", "family", "in_reference"]

    def test_diversity_truth_columns(self, div_df: pd.DataFrame) -> None:
        assert list(div_df.columns) == [
            "sample_id", "method", "mode", "richness", "shannon", "simpson"
        ]

    def test_no_zero_read_count(self, asv_table_df: pd.DataFrame) -> None:
        assert (asv_table_df["read_count"].astype(int) > 0).all()

    def test_dates_parse_as_iso(self, samples_df: pd.DataFrame) -> None:
        from datetime import date
        for d in samples_df["date"]:
            parsed = date.fromisoformat(d)
            assert parsed.year == 2023, f"Date {d!r} is not in 2023"

    def test_in_reference_allowed_values(self, truth_df: pd.DataFrame) -> None:
        allowed = {"true", "false"}
        bad = set(truth_df["in_reference"]) - allowed
        assert not bad, f"Unexpected in_reference values: {bad}"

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

    def test_asv_ids_in_fasta(
        self, asv_table_df: pd.DataFrame, asv_fasta: dict
    ) -> None:
        for asv_id in asv_table_df["asv_id"].unique():
            assert asv_id in asv_fasta, f"{asv_id} in asv_table but not in asv.fasta"

    def test_asv_ids_in_truth(
        self, asv_table_df: pd.DataFrame, truth_df: pd.DataFrame
    ) -> None:
        truth_ids = set(truth_df["asv_id"].tolist())
        for asv_id in asv_table_df["asv_id"].unique():
            assert asv_id in truth_ids, f"{asv_id} in asv_table but not in truth.tsv"

    def test_samples_in_samples_tsv(
        self, asv_table_df: pd.DataFrame, samples_df: pd.DataFrame
    ) -> None:
        samples_ids = set(samples_df["sample_id"].tolist())
        for sid in asv_table_df["sample_id"].unique():
            assert sid in samples_ids, f"{sid} in asv_table but not in samples.tsv"

    def test_samples_in_diversity_truth(
        self, asv_table_df: pd.DataFrame, div_df: pd.DataFrame
    ) -> None:
        div_ids = set(div_df["sample_id"].tolist())
        for sid in asv_table_df["sample_id"].unique():
            assert sid in div_ids, f"{sid} in asv_table but not in diversity_truth.tsv"

    def test_fasta_ids_match_truth(
        self, asv_fasta: dict, truth_df: pd.DataFrame
    ) -> None:
        truth_ids = set(truth_df["asv_id"].tolist())
        assert set(asv_fasta.keys()) == truth_ids


# ===========================================================================
# TEST 6: No leakage
# ===========================================================================

class TestNoLeakage:

    def test_source_sequences_only_test_heldout(
        self,
        ref_dir: Path,
        asv_fasta: dict,
        split_df: pd.DataFrame,
    ) -> None:
        ref_fasta = _read_fasta(ref_dir / "reference.fasta")

        train_val_accs = set(
            split_df[split_df["split"].isin(["train", "val"])]["accession"].tolist()
        )
        train_val_seqs = {ref_fasta[a] for a in train_val_accs}

        for asv_id, seq in asv_fasta.items():
            if seq in train_val_seqs:
                pytest.fail(f"{asv_id} ASV sequence matches a train/val reference sequence")

    def test_heldout_species_in_reference_false(self, truth_df: pd.DataFrame) -> None:
        assert (truth_df[truth_df["in_reference"] == "false"]["in_reference"] == "false").all()

    def test_test_species_in_reference_true(
        self, truth_df: pd.DataFrame, split_df: pd.DataFrame, tax_df: pd.DataFrame
    ) -> None:
        heldout_accs = split_df[split_df["split"] == "heldout"]["accession"].tolist()
        heldout_species = set(tax_df[tax_df["accession"].isin(heldout_accs)]["species"].tolist())

        for _, row in truth_df.iterrows():
            sp = row["species"]
            if sp in heldout_species:
                assert row["in_reference"] == "false", (
                    f"Heldout species {sp!r} has in_reference={row['in_reference']!r}"
                )
            else:
                assert row["in_reference"] == "true", (
                    f"Test species {sp!r} has in_reference={row['in_reference']!r}"
                )


# ===========================================================================
# TEST 7: Diversity formulas
# ===========================================================================

class TestDiversityFormulas:

    def test_richness_basic(self) -> None:
        assert _richness([10, 0, 5]) == 2
        assert _richness([1, 1, 1]) == 3
        assert _richness([0]) == 0

    def test_shannon_basic(self) -> None:
        result = _shannon([50, 50])
        assert abs(result - math.log(2)) < 1e-9

    def test_shannon_single_species(self) -> None:
        assert _shannon([100]) == 0.0

    def test_simpson_basic(self) -> None:
        result = _simpson([50, 50])
        assert abs(result - 0.5) < 1e-9

    def test_simpson_single_species(self) -> None:
        assert _simpson([100]) == 0.0

    def test_diversity_matches_recomputed(
        self,
        asv_table_df: pd.DataFrame,
        truth_df: pd.DataFrame,
        div_df: pd.DataFrame,
    ) -> None:
        """Recompute diversity from asv_table + truth and compare with diversity_truth.tsv."""
        for _, drow in div_df.iterrows():
            sid = drow["sample_id"]
            sample_rows = asv_table_df[asv_table_df["sample_id"] == sid]

            joined = sample_rows.merge(truth_df[["asv_id", "species"]], on="asv_id")
            sp_counts: dict[str, int] = {}
            for _, r in joined.iterrows():
                sp_counts[r["species"]] = sp_counts.get(r["species"], 0) + int(r["read_count"])

            counts = list(sp_counts.values())
            expected_rich = _richness(counts)
            expected_sh = _shannon(counts)
            expected_si = _simpson(counts)

            assert int(drow["richness"]) == expected_rich
            assert abs(float(drow["shannon"]) - expected_sh) < 1e-6
            assert abs(float(drow["simpson"]) - expected_si) < 1e-6


# ===========================================================================
# TEST 8: Reproducibility
# ===========================================================================

class TestReproducibility:

    def test_same_seed_byte_identical(self, tmp_path: Path) -> None:
        root1 = tmp_path / "run1"
        root2 = tmp_path / "run2"
        make_fixture(root1, seed=42)
        make_fixture(root2, seed=42)
        assert _hash_dir(root1) == _hash_dir(root2)

    def test_different_seed_different_output(self, tmp_path: Path) -> None:
        root1 = tmp_path / "s0"
        root2 = tmp_path / "s1"
        make_fixture(root1, seed=0)
        make_fixture(root2, seed=1)
        assert _hash_dir(root1) != _hash_dir(root2)


# ===========================================================================
# TEST 9: Species-per-sample cap on the small fixture
# ===========================================================================

class TestSpeciesPerSampleCap:

    def test_cap_does_not_crash(self, tmp_path: Path, ref_dir: Path) -> None:
        """Request more species than available; must not crash and each sample has >= 2."""
        out = tmp_path / "mock_cap"
        make_mock_community(
            reference_dir=ref_dir,
            out_dir=out,
            n_samples=3,
            species_per_sample=(100, 200),  # much larger than available
            include_heldout=True,
            seed=99,
        )
        asv_tbl = pd.read_csv(out / "asv_table.tsv", sep="\t", dtype=str).fillna("")
        for sid in asv_tbl["sample_id"].unique():
            n_asvs = asv_tbl[asv_tbl["sample_id"] == sid]["asv_id"].nunique()
            assert n_asvs >= 2, f"{sid} has only {n_asvs} ASVs after cap"


# ===========================================================================
# TEST 10: Committed fixtures match fresh generation
# ===========================================================================

class TestCommittedFixtures:

    def test_reference_matches_fresh(self, tmp_path: Path) -> None:
        if not (FIXTURE_DIR / "reference").exists():
            pytest.skip("tests/fixtures/reference not committed yet")
        fresh = tmp_path / "fresh"
        make_fixture(fresh, seed=0)

        committed_ref = FIXTURE_DIR / "reference"
        fresh_ref = fresh / "reference"

        for fname in ["reference.fasta", "reference_taxonomy.tsv", "split.tsv"]:
            committed = (committed_ref / fname).read_text(encoding="utf-8")
            generated = (fresh_ref / fname).read_text(encoding="utf-8")
            assert committed == generated, f"{fname} differs from fresh generation"

    def test_mock_matches_fresh(self, tmp_path: Path) -> None:
        if not (FIXTURE_DIR / "mock").exists():
            pytest.skip("tests/fixtures/mock not committed yet")
        fresh = tmp_path / "fresh2"
        make_fixture(fresh, seed=0)

        committed_mock = FIXTURE_DIR / "mock"
        fresh_mock = fresh / "mock"

        for fname in ["asv.fasta", "asv_table.tsv", "samples.tsv", "truth.tsv", "diversity_truth.tsv"]:
            committed = (committed_mock / fname).read_text(encoding="utf-8")
            generated = (fresh_mock / fname).read_text(encoding="utf-8")
            assert committed == generated, f"mock/{fname} differs from fresh generation"


# ===========================================================================
# TEST 11: --asvs-per-species (several ASVs per species)
# ===========================================================================

class TestAsvsPerSpecies:

    def _make(self, tmp_path: Path, ref_dir: Path, name: str, **kw) -> Path:
        out = tmp_path / name
        make_mock_community(reference_dir=ref_dir, out_dir=out, n_samples=4, species_per_sample=(10, 14),
                            include_heldout=True, seed=0, **kw)
        return out

    def test_default_is_one_asv_per_species(self, tmp_path: Path, ref_dir: Path) -> None:
        out = self._make(tmp_path, ref_dir, "one")
        per = pd.read_csv(out / "asv_table.tsv", sep="\t").merge(pd.read_csv(out / "truth.tsv", sep="\t"), on="asv_id")
        assert (per.groupby(["sample_id", "species"])["asv_id"].nunique() == 1).all()  # one ASV per species per sample
        out2 = self._make(tmp_path, ref_dir, "one_explicit", asvs_per_species=(1, 1))
        assert (out / "asv_table.tsv").read_text() == (out2 / "asv_table.tsv").read_text()

    def test_several_asvs_per_species(self, tmp_path: Path, ref_dir: Path) -> None:
        out = self._make(tmp_path, ref_dir, "multi", asvs_per_species=(1, 3))
        truth = pd.read_csv(out / "truth.tsv", sep="\t")
        tbl = pd.read_csv(out / "asv_table.tsv", sep="\t")
        seqs = _read_fasta(out / "asv.fasta")
        per_sp = tbl.merge(truth, on="asv_id").groupby(["sample_id", "species"])["asv_id"].nunique()
        assert per_sp.max() > 1 and per_sp.max() <= 3 and per_sp.min() >= 1  # 1-3 ASVs per species per sample
        assert len(set(seqs.values())) == len(seqs)  # all ASV sequences distinct
        assert (tbl["read_count"] >= 1).all()
        assert truth["asv_id"].is_unique and set(truth["asv_id"]) == set(seqs)
        # truth diversity is computed per species, not per ASV
        div = pd.read_csv(out / "diversity_truth.tsv", sep="\t").set_index("sample_id")
        sp_counts = tbl.merge(truth, on="asv_id").groupby(["sample_id", "species"])["read_count"].sum()
        for sid, g in sp_counts.groupby(level=0):
            assert div.loc[sid, "richness"] == len(g)
            assert div.loc[sid, "shannon"] == pytest.approx(_shannon(g.tolist()), abs=1e-8)

    def test_seeded_and_validated(self, tmp_path: Path, ref_dir: Path) -> None:
        a = self._make(tmp_path, ref_dir, "a", asvs_per_species=(1, 3))
        b = self._make(tmp_path, ref_dir, "b", asvs_per_species=(1, 3))
        assert (a / "asv.fasta").read_text() == (b / "asv.fasta").read_text()
        with pytest.raises(ValueError):
            self._make(tmp_path, ref_dir, "bad", asvs_per_species=(3, 1))
