"""Tests for reference-completeness experiment harness (T40)."""

from __future__ import annotations

import json
from pathlib import Path
import shutil
from typing import Any

from Bio import SeqIO
import numpy as np
import pandas as pd
import pytest

from src.experiments.completeness import (
    RESULTS_COLUMNS,
    build_results_rows,
    compute_diversity_errors,
    recompute_truth_in_reference,
    run_completeness,
)
from src.experiments.subset_reference import compute_r, subset_reference

FIXTURE_REF = Path("tests/fixtures/reference")
FIXTURE_MOCK = Path("tests/fixtures/mock")


# ---------------------------------------------------------------------------
# Unit Test 1: Species removal counts across fractions
# ---------------------------------------------------------------------------
def test_subset_reference_removal_counts(tmp_path: Path) -> None:
    """subset_reference removes round(fraction * n_eligible) species; fraction 0 removes none and R == 1.0."""
    tax = pd.read_csv(FIXTURE_REF / "reference_taxonomy.tsv", sep="\t", dtype=str)
    split = pd.read_csv(FIXTURE_REF / "split.tsv", sep="\t", dtype=str)
    merged = tax.merge(split, on="accession")
    eligible = merged.loc[merged["split"].isin(["train", "val"]), "species"].unique()
    n_eligible = len(eligible)

    for frac in (0.0, 0.25, 0.5):
        out_dir = tmp_path / f"ref_frac_{frac}"
        subset_reference(FIXTURE_REF, remove_fraction=frac, seed=0, out_dir=out_dir)

        info_path = out_dir / "subset_info.json"
        assert info_path.exists()
        with open(info_path, "r", encoding="utf-8") as f:
            info = json.load(f)

        expected_removed = round(frac * n_eligible)
        assert info["n_eligible"] == n_eligible
        assert info["n_removed"] == expected_removed

        removed_lines = (out_dir / "removed_species.txt").read_text().splitlines()
        assert len(removed_lines) == expected_removed

        if frac == 0.0:
            assert expected_removed == 0
            assert info["R"] == 1.0


# ---------------------------------------------------------------------------
# Unit Test 2: Test and heldout rows preserved; train/val deleted only for removed
# ---------------------------------------------------------------------------
def test_test_and_heldout_accessions_preserved(tmp_path: Path) -> None:
    """All test and heldout accessions are kept; ALL train/val rows of removed species are gone."""
    out_dir = tmp_path / "sub_ref"
    subset_reference(FIXTURE_REF, remove_fraction=0.4, seed=42, out_dir=out_dir)

    src_tax = pd.read_csv(FIXTURE_REF / "reference_taxonomy.tsv", sep="\t", dtype=str)
    src_split = pd.read_csv(FIXTURE_REF / "split.tsv", sep="\t", dtype=str)
    src_m = src_tax.merge(src_split, on="accession")

    sub_tax = pd.read_csv(out_dir / "reference_taxonomy.tsv", sep="\t", dtype=str)
    sub_split = pd.read_csv(out_dir / "split.tsv", sep="\t", dtype=str)
    sub_m = sub_tax.merge(sub_split, on="accession")

    removed_species = set((out_dir / "removed_species.txt").read_text().splitlines())
    assert len(removed_species) > 0

    # 1. All test and heldout rows from source must exist in subset
    for split_type in ("test", "heldout"):
        src_accs = set(src_m.loc[src_m["split"] == split_type, "accession"])
        sub_accs = set(sub_m.loc[sub_m["split"] == split_type, "accession"])
        assert src_accs == sub_accs, f"Mismatch in {split_type} accessions"

    # 2. Train/val rows of removed species must be completely absent
    removed_train_val = sub_m.loc[
        sub_m["species"].isin(removed_species) & sub_m["split"].isin(["train", "val"])
    ]
    assert len(removed_train_val) == 0

    # 3. Train/val rows of kept species must be fully preserved
    kept_species = set(src_m["species"].unique()) - removed_species
    src_kept_train_val = set(
        src_m.loc[src_m["species"].isin(kept_species) & src_m["split"].isin(["train", "val"]), "accession"]
    )
    sub_kept_train_val = set(
        sub_m.loc[sub_m["species"].isin(kept_species) & sub_m["split"].isin(["train", "val"]), "accession"]
    )
    assert src_kept_train_val == sub_kept_train_val


# ---------------------------------------------------------------------------
# Unit Test 3: Seed determinism
# ---------------------------------------------------------------------------
def test_seed_determinism(tmp_path: Path) -> None:
    """Same seed gives identical byte-for-byte outputs; different seed gives different removed set."""
    dir_a = tmp_path / "seed_10_a"
    dir_b = tmp_path / "seed_10_b"
    dir_c = tmp_path / "seed_20"

    subset_reference(FIXTURE_REF, remove_fraction=0.3, seed=10, out_dir=dir_a)
    subset_reference(FIXTURE_REF, remove_fraction=0.3, seed=10, out_dir=dir_b)
    subset_reference(FIXTURE_REF, remove_fraction=0.3, seed=20, out_dir=dir_c)

    # Identical seed -> identical files
    for fname in ("reference.fasta", "reference_taxonomy.tsv", "split.tsv", "removed_species.txt", "subset_info.json"):
        assert (dir_a / fname).read_bytes() == (dir_b / fname).read_bytes()

    # Different seed -> different removed species
    rem_a = (dir_a / "removed_species.txt").read_text().splitlines()
    rem_c = (dir_c / "removed_species.txt").read_text().splitlines()
    assert rem_a != rem_c


# ---------------------------------------------------------------------------
# Unit Test 4: Internal consistency of files and R value
# ---------------------------------------------------------------------------
def test_consistency_and_r_value(tmp_path: Path) -> None:
    """reference.fasta, reference_taxonomy.tsv, and split.tsv agree; subset_info.json and R are correct."""
    out_dir = tmp_path / "sub_ref"
    subset_reference(FIXTURE_REF, remove_fraction=0.35, seed=7, out_dir=out_dir)

    fasta_records = list(SeqIO.parse(out_dir / "reference.fasta", "fasta"))
    fasta_accs = [r.id for r in fasta_records]
    assert len(fasta_accs) == len(set(fasta_accs)), "Duplicate accessions in fasta"

    tax = pd.read_csv(out_dir / "reference_taxonomy.tsv", sep="\t", dtype=str)
    split = pd.read_csv(out_dir / "split.tsv", sep="\t", dtype=str)

    assert set(tax["accession"]) == set(split["accession"]) == set(fasta_accs)
    assert len(tax["accession"]) == len(set(tax["accession"]))
    assert len(split["accession"]) == len(set(split["accession"]))

    # Verify each file preserves the exact row order of its respective source file
    src_tax = pd.read_csv(FIXTURE_REF / "reference_taxonomy.tsv", sep="\t", dtype=str)
    src_split = pd.read_csv(FIXTURE_REF / "split.tsv", sep="\t", dtype=str)
    src_fasta_accs = [r.id for r in SeqIO.parse(FIXTURE_REF / "reference.fasta", "fasta")]

    assert list(tax["accession"]) == [acc for acc in src_tax["accession"] if acc in set(fasta_accs)]
    assert list(split["accession"]) == [acc for acc in src_split["accession"] if acc in set(fasta_accs)]
    assert fasta_accs == [acc for acc in src_fasta_accs if acc in set(fasta_accs)]

    with open(out_dir / "subset_info.json", "r", encoding="utf-8") as f:
        info = json.load(f)

    # Validate R helper
    expected_r = compute_r(info["train_species_original"], info["train_species_remaining"])
    assert info["R"] == pytest.approx(expected_r)
    assert 0.0 < info["R"] < 1.0


# ---------------------------------------------------------------------------
# Unit Test 5: Invalid remove_fraction raises ValueError
# ---------------------------------------------------------------------------
def test_invalid_fractions(tmp_path: Path) -> None:
    """Invalid fractions (-0.1, 1.0, 1.5) raise ValueError."""
    for bad_frac in (-0.1, 1.0, 1.5):
        with pytest.raises(ValueError, match="remove_fraction must be in \\[0, 1\\)"):
            subset_reference(FIXTURE_REF, remove_fraction=bad_frac, seed=0, out_dir=tmp_path / "bad")


# ---------------------------------------------------------------------------
# Unit Test 6: in_reference recomputation
# ---------------------------------------------------------------------------
def test_recompute_truth_in_reference(tmp_path: Path) -> None:
    """Removed species -> 'false', heldout -> 'false', kept train/val species -> 'true'."""
    sub_ref = tmp_path / "sub_ref"
    subset_reference(FIXTURE_REF, remove_fraction=0.5, seed=12, out_dir=sub_ref)

    out_truth = tmp_path / "truth.tsv"
    recompute_truth_in_reference(FIXTURE_MOCK / "truth.tsv", sub_ref, out_truth)

    recomputed = pd.read_csv(out_truth, sep="\t", dtype=str)
    removed = set((sub_ref / "removed_species.txt").read_text().splitlines())

    src_tax = pd.read_csv(FIXTURE_REF / "reference_taxonomy.tsv", sep="\t", dtype=str)
    src_split = pd.read_csv(FIXTURE_REF / "split.tsv", sep="\t", dtype=str)
    src_m = src_tax.merge(src_split, on="accession")
    heldout_species = set(src_m.loc[src_m["split"] == "heldout", "species"].unique())

    for _, row in recomputed.iterrows():
        sp = row["species"]
        in_ref = row["in_reference"]
        if sp in removed:
            assert in_ref == "false", f"Removed species {sp} should have in_reference='false'"
        elif sp in heldout_species:
            assert in_ref == "false", f"Heldout species {sp} should have in_reference='false'"
        else:
            assert in_ref == "true", f"Kept reference species {sp} should have in_reference='true'"


# ---------------------------------------------------------------------------
# Unit Test 7: Diversity error calculation
# ---------------------------------------------------------------------------
def test_compute_diversity_errors() -> None:
    """Hand-crafted diversity estimates vs truth produce exact mean absolute errors."""
    truth_data = {
        "sample_id": ["S1", "S2"],
        "method": ["truth", "truth"],
        "mode": ["hard", "hard"],
        "richness": [10.0, 20.0],
        "shannon": [2.0, 3.0],
        "simpson": [0.8, 0.9],
    }
    truth_df = pd.DataFrame(truth_data)

    est_data = {
        "sample_id": ["S1", "S2", "S1", "S2"],
        "method": ["cnn", "cnn", "cnn", "cnn"],
        "mode": ["hard", "hard", "soft", "soft"],
        "richness": [12.0, 16.0, 11.5, 22.0],
        "shannon": [2.1, 2.8, 2.05, 3.1],
        "simpson": [0.85, 0.88, 0.82, 0.92],
    }
    est_df = pd.DataFrame(est_data)

    errors = compute_diversity_errors(est_df, truth_df)

    hard_row = errors.loc[(errors["method"] == "cnn") & (errors["mode"] == "hard")].iloc[0]
    # S1 err = |12 - 10| = 2, S2 err = |16 - 20| = 4 -> mean = 3.0
    assert hard_row["richness_abs_err"] == pytest.approx(3.0)
    # S1 err = |2.1 - 2.0| = 0.1, S2 err = |2.8 - 3.0| = 0.2 -> mean = 0.15
    assert hard_row["shannon_abs_err"] == pytest.approx(0.15)
    # S1 err = |0.85 - 0.8| = 0.05, S2 err = |0.88 - 0.9| = 0.02 -> mean = 0.035
    assert hard_row["simpson_abs_err"] == pytest.approx(0.035)

    soft_row = errors.loc[(errors["method"] == "cnn") & (errors["mode"] == "soft")].iloc[0]
    # S1 err = 1.5, S2 err = 2.0 -> mean = 1.75
    assert soft_row["richness_abs_err"] == pytest.approx(1.75)


# ---------------------------------------------------------------------------
# Unit Test 8: Results rows builder schema and empty cells
# ---------------------------------------------------------------------------
def test_build_results_rows() -> None:
    """Exact column order; classification vs diversity row kinds have the right empty cells."""
    metrics_data = {
        "method": ["cnn"],
        "rank": ["species"],
        "subset": ["known"],
        "n": [50],
        "accuracy": [0.85],
        "precision": [0.82],
        "recall": [0.80],
        "f1": [0.81],
        "ece": [0.035],
    }
    metrics_df = pd.DataFrame(metrics_data)

    div_err_data = {
        "method": ["cnn"],
        "mode": ["hard"],
        "richness_abs_err": [2.5],
        "shannon_abs_err": [0.12],
        "simpson_abs_err": [0.04],
    }
    div_errors_df = pd.DataFrame(div_err_data)

    res_df = build_results_rows(
        fraction=0.2, r_val=0.75, rep=1, metrics_df=metrics_df, diversity_errors_df=div_errors_df
    )

    assert list(res_df.columns) == RESULTS_COLUMNS

    cls_row = res_df.iloc[0]
    assert cls_row["fraction"] == 0.2
    assert cls_row["R"] == 0.75
    assert cls_row["rep"] == 1
    assert cls_row["method"] == "cnn"
    assert cls_row["mode"] == ""
    assert cls_row["rank"] == "species"
    assert cls_row["subset"] == "known"
    assert cls_row["accuracy"] == "0.85"
    assert cls_row["f1"] == "0.81"
    assert cls_row["ece"] == "0.035"
    assert cls_row["richness_abs_err"] == ""
    assert cls_row["shannon_abs_err"] == ""
    assert cls_row["simpson_abs_err"] == ""

    div_row = res_df.iloc[1]
    assert div_row["mode"] == "hard"
    assert div_row["rank"] == ""
    assert div_row["subset"] == ""
    assert div_row["accuracy"] == ""
    assert div_row["f1"] == ""
    assert div_row["ece"] == ""
    assert div_row["richness_abs_err"] == "2.5"
    assert div_row["shannon_abs_err"] == "0.12"
    assert div_row["simpson_abs_err"] == "0.04"


# ---------------------------------------------------------------------------
# Unit Test 9: Skip-existing resume logic (monkeypatched stubs)
# ---------------------------------------------------------------------------
def test_resume_skip_existing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Running run_completeness twice with --skip-existing calls train once per run and avoids duplicate rows."""
    train_call_count = [0]
    classify_call_count = [0]

    def dummy_train(reference_dir: Path, seed: int = 0, epochs: int = 30) -> Path:
        train_call_count[0] += 1
        model_dir = reference_dir / "model"
        model_dir.mkdir(parents=True, exist_ok=True)
        (model_dir / "config.json").write_text(json.dumps({"tau": 0.7}))
        return model_dir

    def dummy_cnn_classify(asv_fasta: Path, reference_dir: Path, out_dir: Path, tau: float = 0.7) -> Path:
        classify_call_count[0] += 1
        out_dir.mkdir(parents=True, exist_ok=True)
        # Dummy predictions.tsv
        asvs = [r.id for r in SeqIO.parse(asv_fasta, "fasta")]
        rows = [f"{aid}\tcnn\tThunnus albacares\tspecies\t0.9\tassigned\t" for aid in asvs]
        (out_dir / "predictions.tsv").write_text(
            "asv_id\tmethod\tpredicted_taxon\trank\tconfidence\tstatus\tcluster_id\n" + "\n".join(rows) + "\n"
        )
        return out_dir / "predictions.tsv"

    monkeypatch.setattr("src.experiments.completeness.cnn_train", dummy_train)
    monkeypatch.setattr("src.experiments.completeness.cnn_classify", dummy_cnn_classify)

    out_runs = tmp_path / "completeness_runs"
    fractions = [0.0, 0.2]
    reps = 1

    # First run
    run_completeness(
        reference_dir=FIXTURE_REF,
        mock_dir=FIXTURE_MOCK,
        out=out_runs,
        fractions=fractions,
        reps=reps,
        epochs=1,
        skip_existing=True,
        methods=["cnn"],
    )

    assert train_call_count[0] == 2  # fraction 0.0 and fraction 0.2
    assert classify_call_count[0] == 2

    results_file = out_runs / "results.tsv"
    assert results_file.exists()
    first_row_count = len(results_file.read_text().splitlines())

    # Second run with skip_existing=True: should skip both!
    run_completeness(
        reference_dir=FIXTURE_REF,
        mock_dir=FIXTURE_MOCK,
        out=out_runs,
        fractions=fractions,
        reps=reps,
        epochs=1,
        skip_existing=True,
        methods=["cnn"],
    )

    assert train_call_count[0] == 2  # Not called again
    assert classify_call_count[0] == 2
    assert len(results_file.read_text().splitlines()) == first_row_count  # No duplicate rows


# ---------------------------------------------------------------------------
# End-to-End Test 10: Run harness on fixtures
# ---------------------------------------------------------------------------
def test_completeness_e2e(tmp_path: Path) -> None:
    """Run real harness on fixtures with CNN (and MMseqs2 if available).

    Verifies header, R values, diversity rows, invariant evaluation set size, and novelty counting.
    """
    methods = ["cnn"]
    if shutil.which("mmseqs") is not None:
        methods.append("mmseqs2")

    out_runs = tmp_path / "e2e_completeness"
    run_completeness(
        reference_dir=FIXTURE_REF,
        mock_dir=FIXTURE_MOCK,
        out=out_runs,
        fractions=[0.0, 0.5],
        reps=1,
        epochs=1,
        skip_existing=False,
        methods=methods,
    )

    results_file = out_runs / "results.tsv"
    assert results_file.exists()

    df = pd.read_csv(results_file, sep="\t", dtype=str, keep_default_na=False)
    assert list(df.columns) == RESULTS_COLUMNS

    # Check both fractions exist
    fracs = sorted(df["fraction"].astype(float).unique().tolist())
    assert fracs == [0.0, 0.5]

    # Check R == 1.0 for frac 0.0 and R < 1.0 for frac 0.5
    r_f0 = df.loc[df["fraction"] == "0.0", "R"].astype(float).iloc[0]
    r_f5 = df.loc[df["fraction"] == "0.5", "R"].astype(float).iloc[0]
    assert r_f0 == 1.0
    assert r_f5 < 1.0

    # Check diversity rows exist for cnn hard and soft
    cnn_hard = df[(df["method"] == "cnn") & (df["mode"] == "hard")]
    cnn_soft = df[(df["method"] == "cnn") & (df["mode"] == "soft")]
    assert len(cnn_hard) == 2  # one per fraction
    assert len(cnn_soft) == 2

    # Verify number of evaluated ASVs at subset "all" is identical across fractions
    m0 = pd.read_csv(out_runs / "f0.00_rep0" / "metrics.tsv", sep="\t", dtype=str)
    m5 = pd.read_csv(out_runs / "f0.50_rep0" / "metrics.tsv", sep="\t", dtype=str)
    n0_all = m0.loc[(m0["method"] == "cnn") & (m0["rank"] == "species") & (m0["subset"] == "all"), "n"].iloc[0]
    n5_all = m5.loc[(m5["method"] == "cnn") & (m5["rank"] == "species") & (m5["subset"] == "all"), "n"].iloc[0]
    assert n0_all == n5_all, "The evaluation set size must not change across fractions"

    # Check a removed species in fraction 0.5 run is counted as novel (in_reference == 'false')
    sub_ref_5 = out_runs / "f0.50_rep0" / "reference"
    removed_species = (sub_ref_5 / "removed_species.txt").read_text().splitlines()
    assert len(removed_species) > 0

    truth_5 = pd.read_csv(out_runs / "f0.50_rep0" / "truth.tsv", sep="\t", dtype=str)
    for rem_sp in removed_species:
        matching_asvs = truth_5.loc[truth_5["species"] == rem_sp]
        if len(matching_asvs) > 0:
            assert (matching_asvs["in_reference"] == "false").all()
