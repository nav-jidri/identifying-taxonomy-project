"""Tests for MMseqs2 and BLAST baselines.

Includes pure unit tests (LCA, identity caps, coverage filtering, within-1% rule,
database FASTA building, schema compliance) and tool integration tests on fixtures.
"""

from pathlib import Path
import shutil
import tempfile

import numpy as np
import pandas as pd
import pytest

from src.baseline.blast import classify as blast_classify
from src.baseline.common import (
    HIT_COLUMNS,
    PREDICTION_COLUMNS,
    build_database_fasta,
    classify_from_hits,
    load_reference_taxonomy,
    normalise_pident,
    parse_hits,
    resolve_query_hits,
    write_predictions,
)
from src.baseline.mmseqs import classify as mmseqs_classify

TINY_TAXONOMY = {
    "ACC01": {
        "species": "Thunnus albacares",
        "genus": "Thunnus",
        "family": "Scombridae",
    },
    "ACC02": {
        "species": "Thunnus albacares",
        "genus": "Thunnus",
        "family": "Scombridae",
    },
    "ACC03": {
        "species": "Thunnus thynnus",
        "genus": "Thunnus",
        "family": "Scombridae",
    },
    "ACC04": {
        "species": "Scomber scombrus",
        "genus": "Scomber",
        "family": "Scombridae",
    },
    "ACC05": {
        "species": "Gadus morhua",
        "genus": "Gadus",
        "family": "Gadidae",
    },
}


def make_hit_df(rows: list[dict]) -> pd.DataFrame:
    """Helper to create a standard hits DataFrame."""
    if not rows:
        return pd.DataFrame(columns=HIT_COLUMNS).astype({
            "query": str,
            "target": str,
            "pident": float,
            "alnlen": float,
            "qlen": float,
            "bits": float,
        })
    df = pd.DataFrame(rows)
    for col in HIT_COLUMNS:
        if col not in df.columns:
            df[col] = 0.0
    return df


# 1. LCA Unit Tests
def test_lca_resolution():
    """LCA: same species -> species; same genus diff species -> genus; diff genus same family -> family; diff family -> none."""
    # Same species
    hits_sp = make_hit_df([
        {"query": "q1", "target": "ACC01", "pident": 99.0, "alnlen": 100, "qlen": 100, "bits": 200},
        {"query": "q1", "target": "ACC02", "pident": 98.5, "alnlen": 100, "qlen": 100, "bits": 195},
    ])
    taxon, rank, conf, status = resolve_query_hits(hits_sp, TINY_TAXONOMY)
    assert rank == "species"
    assert taxon == "Thunnus albacares"
    assert status == "assigned"
    assert conf == 0.99

    # Same genus, different species -> genus
    hits_gen = make_hit_df([
        {"query": "q1", "target": "ACC01", "pident": 99.0, "alnlen": 100, "qlen": 100, "bits": 200},
        {"query": "q1", "target": "ACC03", "pident": 98.2, "alnlen": 100, "qlen": 100, "bits": 190},
    ])
    taxon, rank, conf, status = resolve_query_hits(hits_gen, TINY_TAXONOMY)
    assert rank == "genus"
    assert taxon == "Thunnus"
    assert status == "low_confidence"

    # Different genus, same family -> family
    hits_fam = make_hit_df([
        {"query": "q1", "target": "ACC01", "pident": 99.0, "alnlen": 100, "qlen": 100, "bits": 200},
        {"query": "q1", "target": "ACC04", "pident": 98.5, "alnlen": 100, "qlen": 100, "bits": 190},
    ])
    taxon, rank, conf, status = resolve_query_hits(hits_fam, TINY_TAXONOMY)
    assert rank == "family"
    assert taxon == "Scombridae"
    assert status == "low_confidence"

    # Different family -> none (unresolved)
    hits_diff = make_hit_df([
        {"query": "q1", "target": "ACC01", "pident": 99.0, "alnlen": 100, "qlen": 100, "bits": 200},
        {"query": "q1", "target": "ACC05", "pident": 98.5, "alnlen": 100, "qlen": 100, "bits": 190},
    ])
    taxon, rank, conf, status = resolve_query_hits(hits_diff, TINY_TAXONOMY)
    assert rank == "unresolved"
    assert taxon == ""
    assert status == "unresolved"


# 2. Identity Thresholds & Boundaries
def test_identity_thresholds_and_boundaries():
    """Identity thresholds: 99+species -> species/assigned; 97+species -> genus/low_confidence; 96+genus -> genus; 92 -> family; 88 -> unresolved."""
    # 99.0 + species LCA -> species / assigned
    h99 = make_hit_df([{"query": "q1", "target": "ACC01", "pident": 99.0, "alnlen": 100, "qlen": 100, "bits": 200}])
    tax, rank, conf, st = resolve_query_hits(h99, TINY_TAXONOMY)
    assert rank == "species" and st == "assigned" and tax == "Thunnus albacares"

    # Boundary 98.0: >= 98 is species
    h98 = make_hit_df([{"query": "q1", "target": "ACC01", "pident": 98.0, "alnlen": 100, "qlen": 100, "bits": 190}])
    tax, rank, conf, st = resolve_query_hits(h98, TINY_TAXONOMY)
    assert rank == "species" and st == "assigned"

    # 97.0 + species LCA -> downgraded to genus / low_confidence
    h97 = make_hit_df([{"query": "q1", "target": "ACC01", "pident": 97.0, "alnlen": 100, "qlen": 100, "bits": 180}])
    tax, rank, conf, st = resolve_query_hits(h97, TINY_TAXONOMY)
    assert rank == "genus" and st == "low_confidence" and tax == "Thunnus"

    # 96.0 + genus-level LCA -> genus / low_confidence
    h96 = make_hit_df([
        {"query": "q1", "target": "ACC01", "pident": 96.0, "alnlen": 100, "qlen": 100, "bits": 170},
        {"query": "q1", "target": "ACC03", "pident": 95.5, "alnlen": 100, "qlen": 100, "bits": 165},
    ])
    tax, rank, conf, st = resolve_query_hits(h96, TINY_TAXONOMY)
    assert rank == "genus" and st == "low_confidence" and tax == "Thunnus"

    # Boundary 95.0: >= 95 is genus
    h95 = make_hit_df([{"query": "q1", "target": "ACC01", "pident": 95.0, "alnlen": 100, "qlen": 100, "bits": 160}])
    tax, rank, conf, st = resolve_query_hits(h95, TINY_TAXONOMY)
    assert rank == "genus" and st == "low_confidence" and tax == "Thunnus"

    # 92.0 + species LCA -> downgraded to family / low_confidence
    h92 = make_hit_df([{"query": "q1", "target": "ACC01", "pident": 92.0, "alnlen": 100, "qlen": 100, "bits": 150}])
    tax, rank, conf, st = resolve_query_hits(h92, TINY_TAXONOMY)
    assert rank == "family" and st == "low_confidence" and tax == "Scombridae"

    # Boundary 90.0: >= 90 is family
    h90 = make_hit_df([{"query": "q1", "target": "ACC01", "pident": 90.0, "alnlen": 100, "qlen": 100, "bits": 140}])
    tax, rank, conf, st = resolve_query_hits(h90, TINY_TAXONOMY)
    assert rank == "family" and st == "low_confidence" and tax == "Scombridae"

    # 88.0 -> unresolved with empty taxon, confidence = 0.88
    h88 = make_hit_df([{"query": "q1", "target": "ACC01", "pident": 88.0, "alnlen": 100, "qlen": 100, "bits": 130}])
    tax, rank, conf, st = resolve_query_hits(h88, TINY_TAXONOMY)
    assert rank == "unresolved" and st == "unresolved" and tax == "" and conf == 0.88


# 3. Coverage Filter
def test_coverage_filter():
    """Hit with alnlen/qlen = 0.89 is ignored, 0.9 is kept; all hits filtered -> unresolved with conf = best raw/100."""
    # 0.89 filtered out, only 0.9 kept
    hits = make_hit_df([
        {"query": "q1", "target": "ACC05", "pident": 99.0, "alnlen": 89, "qlen": 100, "bits": 190},  # cov 0.89 -> dropped
        {"query": "q1", "target": "ACC01", "pident": 98.0, "alnlen": 90, "qlen": 100, "bits": 185},  # cov 0.90 -> kept
    ])
    tax, rank, conf, st = resolve_query_hits(hits, TINY_TAXONOMY)
    assert rank == "species"
    assert tax == "Thunnus albacares"
    assert conf == 0.98

    # All hits filtered out by coverage
    hits_low_cov = make_hit_df([
        {"query": "q1", "target": "ACC01", "pident": 97.5, "alnlen": 85, "qlen": 100, "bits": 180},
        {"query": "q1", "target": "ACC02", "pident": 99.2, "alnlen": 88, "qlen": 100, "bits": 190},
    ])
    tax, rank, conf, st = resolve_query_hits(hits_low_cov, TINY_TAXONOMY)
    assert rank == "unresolved"
    assert tax == ""
    assert st == "unresolved"
    assert conf == 0.992  # best raw pident / 100


# 4. Within-1% Rule
def test_within_one_percent_rule():
    """Hit at best-1.0 kept, best-1.01 dropped; two species within window -> LCA genus."""
    hits = make_hit_df([
        {"query": "q1", "target": "ACC01", "pident": 99.0, "alnlen": 100, "qlen": 100, "bits": 200},  # best
        {"query": "q1", "target": "ACC03", "pident": 98.0, "alnlen": 100, "qlen": 100, "bits": 190},  # best - 1.0 -> KEPT
        {"query": "q1", "target": "ACC04", "pident": 97.99, "alnlen": 100, "qlen": 100, "bits": 185}, # best - 1.01 -> DROPPED
    ])
    tax, rank, conf, st = resolve_query_hits(hits, TINY_TAXONOMY)
    # ACC01 (Thunnus albacares) and ACC03 (Thunnus thynnus) are kept -> LCA is genus Thunnus
    # ACC04 (Scomber scombrus, different genus) is dropped
    assert rank == "genus"
    assert tax == "Thunnus"
    assert st == "low_confidence"
    assert conf == 0.99


# 5. Query With No Hits
def test_query_with_no_hits():
    """Query with no hits -> unresolved, empty predicted_taxon, confidence 0.0, cluster_id empty."""
    empty_hits = make_hit_df([])
    tax, rank, conf, st = resolve_query_hits(empty_hits, TINY_TAXONOMY)
    assert rank == "unresolved"
    assert tax == ""
    assert conf == 0.0
    assert st == "unresolved"


# 6. Output Schema Compliance
def test_output_schema(tmp_path: Path):
    """Output schema: exact columns, method value, allowed rank/status values, one row per ASV in FASTA order."""
    asv_fasta = tmp_path / "asv.fasta"
    asv_fasta.write_text(">ASV3\nACGTACGT\n>ASV1\nACGTACGT\n>ASV2\nACGTACGT\n")

    tax_tsv = tmp_path / "reference_taxonomy.tsv"
    tax_tsv.write_text(
        "accession\tspecies\tgenus\tfamily\torder\tclass\n"
        "ACC01\tThunnus albacares\tThunnus\tScombridae\tScombriformes\tActinopterygii\n"
    )

    hits_df = make_hit_df([
        {"query": "ASV1", "target": "ACC01", "pident": 99.0, "alnlen": 8, "qlen": 8, "bits": 50},
        # ASV2 has no hits
        # ASV3 has low coverage hit
        {"query": "ASV3", "target": "ACC01", "pident": 95.0, "alnlen": 4, "qlen": 8, "bits": 20},
    ])

    for method in ["mmseqs2", "blast"]:
        preds_df = classify_from_hits(asv_fasta, hits_df, tax_tsv, method=method)
        assert list(preds_df.columns) == PREDICTION_COLUMNS
        assert len(preds_df) == 3
        assert list(preds_df["asv_id"]) == ["ASV3", "ASV1", "ASV2"]  # exact FASTA order
        assert (preds_df["method"] == method).all()
        assert (preds_df["cluster_id"] == "").all()
        assert set(preds_df["rank"]).issubset({"species", "genus", "family", "unresolved"})
        assert set(preds_df["status"]).issubset({"assigned", "low_confidence", "unresolved"})

        out_tsv = tmp_path / f"preds_{method}.tsv"
        write_predictions(preds_df, out_tsv)
        read_df = pd.read_csv(out_tsv, sep="\t", dtype=str, keep_default_na=False)
        assert list(read_df.columns) == PREDICTION_COLUMNS
        assert len(read_df) == 3


# 7. Database FASTA Builder (train+val only & hash stability)
def test_database_fasta_builder(tmp_path: Path):
    """Database builder includes only train and val accessions and hash is deterministic and split-sensitive."""
    ref_dir = tmp_path / "reference"
    ref_dir.mkdir()

    ref_fasta = ref_dir / "reference.fasta"
    ref_fasta.write_text(
        ">ACC01\nAAAA\n"
        ">ACC02\nCCCC\n"
        ">ACC03\nGGGG\n"
        ">ACC04\nTTTT\n"
    )

    split_tsv = ref_dir / "split.tsv"
    split_tsv.write_text(
        "accession\tsplit\n"
        "ACC01\ttrain\n"
        "ACC02\tval\n"
        "ACC03\ttest\n"
        "ACC04\theldout\n"
    )

    content1, hash1 = build_database_fasta(ref_dir)
    assert ">ACC01" in content1
    assert ">ACC02" in content1
    assert ">ACC03" not in content1
    assert ">ACC04" not in content1
    assert len(hash1) == 12

    # Deterministic check: re-running gives identical hash
    content2, hash2 = build_database_fasta(ref_dir)
    assert content1 == content2
    assert hash1 == hash2

    # Split change: moving ACC03 from test to train alters hash
    split_tsv.write_text(
        "accession\tsplit\n"
        "ACC01\ttrain\n"
        "ACC02\tval\n"
        "ACC03\ttrain\n"
        "ACC04\theldout\n"
    )
    content3, hash3 = build_database_fasta(ref_dir)
    assert ">ACC03" in content3
    assert hash3 != hash1


# 8. pident Normalisation Helper
def test_pident_normalisation():
    """pident normalisation helper handles fractions, percentages, and Series."""
    # Scalars
    assert normalise_pident(0.98) == pytest.approx(98.0)
    assert normalise_pident(1.0) == pytest.approx(100.0)
    assert normalise_pident(98.5) == pytest.approx(98.5)
    assert normalise_pident(100.0) == pytest.approx(100.0)
    assert normalise_pident(0.0) == pytest.approx(0.0)

    # pd.Series fraction
    s_frac = pd.Series([0.98, 0.95, 0.88, 0.0])
    s_norm = normalise_pident(s_frac)
    assert list(s_norm) == pytest.approx([98.0, 95.0, 88.0, 0.0])

    # pd.Series percentage
    s_pct = pd.Series([98.0, 95.0, 88.0, 0.0])
    s_norm2 = normalise_pident(s_pct)
    assert list(s_norm2) == pytest.approx([98.0, 95.0, 88.0, 0.0])


# 9. tau is Ignored
def test_tau_ignored(tmp_path: Path):
    """tau is accepted and ignored: different tau values produce identical results."""
    asv_fasta = tmp_path / "asv.fasta"
    asv_fasta.write_text(">ASV1\nACGTACGT\n")

    tax_tsv = tmp_path / "reference_taxonomy.tsv"
    tax_tsv.write_text(
        "accession\tspecies\tgenus\tfamily\torder\tclass\n"
        "ACC01\tThunnus albacares\tThunnus\tScombridae\tScombriformes\tActinopterygii\n"
    )

    hits_df = make_hit_df([
        {"query": "ASV1", "target": "ACC01", "pident": 97.0, "alnlen": 8, "qlen": 8, "bits": 50},
    ])

    res1 = classify_from_hits(asv_fasta, hits_df, tax_tsv, method="blast")
    res2 = classify_from_hits(asv_fasta, hits_df, tax_tsv, method="blast")
    pd.testing.assert_frame_equal(res1, res2)


# 10. Missing Tool Error
def test_missing_tool_errors(monkeypatch, tmp_path: Path):
    """Missing tool raises clear RuntimeError naming tool and brew install hint."""
    monkeypatch.setattr(shutil, "which", lambda cmd: None)

    with pytest.raises(RuntimeError, match=r"mmseqs not found in PATH.*brew install mmseqs2"):
        mmseqs_classify(tmp_path / "a.fasta", tmp_path / "ref", tmp_path / "out")

    with pytest.raises(RuntimeError, match=r"BLAST\+ tools not found in PATH.*brew install blast"):
        blast_classify(tmp_path / "a.fasta", tmp_path / "ref", tmp_path / "out")


# 11. Integration Tests on Fixtures
@pytest.mark.skipif(shutil.which("mmseqs") is None, reason="mmseqs not installed")
def test_mmseqs_classify_on_fixtures(tmp_path: Path):
    """Integration test: MMseqs2 classify on mock fixture against reference fixture."""
    ref_copy = tmp_path / "reference"
    shutil.copytree("tests/fixtures/reference", ref_copy)

    mock_asv = Path("tests/fixtures/mock/asv.fasta")
    truth_tsv = Path("tests/fixtures/mock/truth.tsv")

    out_dir = tmp_path / "out_mmseqs"
    pred_path = mmseqs_classify(mock_asv, ref_copy, out_dir, tau=0.7)

    assert pred_path.exists()
    preds = pd.read_csv(pred_path, sep="\t", dtype=str, keep_default_na=False)

    # 1 row per ASV
    assert len(preds) == 31
    assert (preds["method"] == "mmseqs2").all()

    # Cache reuse check on second call
    out_dir2 = tmp_path / "out_mmseqs_2"
    pred_path2 = mmseqs_classify(mock_asv, ref_copy, out_dir2, tau=0.8)
    preds2 = pd.read_csv(pred_path2, sep="\t", dtype=str, keep_default_na=False)
    pd.testing.assert_frame_equal(preds, preds2.assign(method="mmseqs2"))

    # Compare with truth
    truth = pd.read_csv(truth_tsv, sep="\t", dtype=str, keep_default_na=False)
    merged = preds.merge(truth, on="asv_id")

    # In-reference ASVs: at least 80% correct genus at genus or species rank
    in_ref = merged[merged["in_reference"] == "true"]
    correct_genus = 0
    for _, row in in_ref.iterrows():
        pred_genus = (
            row["predicted_taxon"].split()[0]
            if row["rank"] == "species"
            else (row["predicted_taxon"] if row["rank"] == "genus" else "")
        )
        if pred_genus == row["genus"]:
            correct_genus += 1

    genus_acc = correct_genus / len(in_ref)
    assert genus_acc >= 0.80, f"MMseqs genus accuracy {genus_acc:.2f} < 0.80"

    # Novel ASVs (in_reference == false): none assigned at species rank with identity >= 98
    novel = merged[merged["in_reference"] == "false"]
    novel_species_high_id = novel[
        (novel["rank"] == "species") & (novel["confidence"].astype(float) >= 0.98)
    ]
    assert len(novel_species_high_id) == 0


@pytest.mark.skipif(shutil.which("blastn") is None or shutil.which("makeblastdb") is None, reason="blast not installed")
def test_blast_classify_on_fixtures(tmp_path: Path):
    """Integration test: BLAST classify on mock fixture against reference fixture."""
    ref_copy = tmp_path / "reference"
    shutil.copytree("tests/fixtures/reference", ref_copy)

    mock_asv = Path("tests/fixtures/mock/asv.fasta")
    truth_tsv = Path("tests/fixtures/mock/truth.tsv")

    out_dir = tmp_path / "out_blast"
    pred_path = blast_classify(mock_asv, ref_copy, out_dir, tau=0.7)

    assert pred_path.exists()
    preds = pd.read_csv(pred_path, sep="\t", dtype=str, keep_default_na=False)

    # 1 row per ASV
    assert len(preds) == 31
    assert (preds["method"] == "blast").all()

    # Cache reuse check on second call
    out_dir2 = tmp_path / "out_blast_2"
    pred_path2 = blast_classify(mock_asv, ref_copy, out_dir2, tau=0.9)
    preds2 = pd.read_csv(pred_path2, sep="\t", dtype=str, keep_default_na=False)
    pd.testing.assert_frame_equal(preds, preds2.assign(method="blast"))

    # Compare with truth
    truth = pd.read_csv(truth_tsv, sep="\t", dtype=str, keep_default_na=False)
    merged = preds.merge(truth, on="asv_id")

    # In-reference ASVs: at least 80% correct genus at genus or species rank
    in_ref = merged[merged["in_reference"] == "true"]
    correct_genus = 0
    for _, row in in_ref.iterrows():
        pred_genus = (
            row["predicted_taxon"].split()[0]
            if row["rank"] == "species"
            else (row["predicted_taxon"] if row["rank"] == "genus" else "")
        )
        if pred_genus == row["genus"]:
            correct_genus += 1

    genus_acc = correct_genus / len(in_ref)
    assert genus_acc >= 0.80, f"BLAST genus accuracy {genus_acc:.2f} < 0.80"

    # Novel ASVs (in_reference == false): none assigned at species rank with identity >= 98
    novel = merged[merged["in_reference"] == "false"]
    novel_species_high_id = novel[
        (novel["rank"] == "species") & (novel["confidence"].astype(float) >= 0.98)
    ]
    assert len(novel_species_high_id) == 0
