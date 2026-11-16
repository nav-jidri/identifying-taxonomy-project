"""Tests for the pipeline entry point and figure generation scripts (T41)."""

import json
from pathlib import Path
import shutil

import numpy as np
import pandas as pd
from PIL import Image
import pytest

from scripts.figures import (
    fig_accuracy_by_rank,
    fig_completeness,
    fig_diversity_hard_soft,
    fig_novelty_umap,
    fig_reliability,
)
from src.models.train import train as cnn_train
from src.pipeline.run import ALLOWED_METHODS, PREDICTION_COLUMNS, run_pipeline

FIXTURES_DIR = Path(__file__).parent / "fixtures"
REF_FIXTURE = FIXTURES_DIR / "reference"
MOCK_FIXTURE = FIXTURES_DIR / "mock"


@pytest.fixture(scope="module")
def trained_ref_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Create a temporary copy of the fixture reference and train CNN for 1 epoch."""
    tmp_dir = tmp_path_factory.mktemp("ref_trained")
    ref_copy = tmp_dir / "reference"
    shutil.copytree(REF_FIXTURE, ref_copy)
    cnn_train(ref_copy, seed=0, epochs=1)
    assert (ref_copy / "model" / "model.pt").exists()
    assert (ref_copy / "model" / "config.json").exists()
    assert (ref_copy / "model" / "temperature.json").exists()
    return ref_copy


@pytest.fixture(scope="module")
def executed_pipeline_run(trained_ref_dir: Path, tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Run pipeline end-to-end once for module tests and figures."""
    out_dir = tmp_path_factory.mktemp("run_pipeline_fixture")
    methods = ["cnn"]
    if shutil.which("mmseqs") is not None:
        methods.append("mmseqs2")
    if shutil.which("blastn") is not None and shutil.which("makeblastdb") is not None:
        methods.append("blast")

    run_pipeline(
        asv_fasta=MOCK_FIXTURE / "asv.fasta",
        asv_table=MOCK_FIXTURE / "asv_table.tsv",
        samples=MOCK_FIXTURE / "samples.tsv",
        reference_dir=trained_ref_dir,
        out=out_dir,
        truth=MOCK_FIXTURE / "truth.tsv",
        methods=methods,
        seed=42,
    )
    return out_dir


def test_pipeline_end_to_end_with_truth(trained_ref_dir: Path, executed_pipeline_run: Path):
    """Test 1: Full end-to-end execution with truth.

    Checks existence, schema, column values, and run_summary.json contents.
    """
    out_dir = executed_pipeline_run
    methods = ["cnn"]
    if shutil.which("mmseqs") is not None:
        methods.append("mmseqs2")
    if shutil.which("blastn") is not None and shutil.which("makeblastdb") is not None:
        methods.append("blast")

    # Output files exist
    assert (out_dir / "predictions.tsv").exists()
    assert (out_dir / "probabilities.parquet").exists()
    assert (out_dir / "diversity.tsv").exists()
    assert (out_dir / "metrics.tsv").exists()
    assert (out_dir / "samples.tsv").exists()
    assert (out_dir / "run_summary.json").exists()
    assert (out_dir / "diversity_truth.tsv").exists()

    # Predictions schema & values
    preds = pd.read_csv(out_dir / "predictions.tsv", sep="\t", dtype=str, keep_default_na=False)
    assert list(preds.columns) == PREDICTION_COLUMNS
    assert set(preds["method"].unique()) == set(methods)

    # Each ASV should appear once per method
    mock_asv_df = pd.read_csv(MOCK_FIXTURE / "asv_table.tsv", sep="\t", dtype=str)
    n_mock_asvs = len(set(mock_asv_df["asv_id"]))
    for m in methods:
        m_preds = preds[preds["method"] == m]
        assert len(m_preds) == n_mock_asvs
        assert set(m_preds["status"].unique()).issubset({"assigned", "low_confidence", "unresolved"})
        assert set(m_preds["rank"].unique()).issubset({"species", "genus", "family", "unresolved"})

    # Check probabilities parquet
    probs = pd.read_parquet(out_dir / "probabilities.parquet")
    assert list(probs.columns) == ["asv_id", "taxon", "prob"]

    # Diversity schema & rows
    div = pd.read_csv(out_dir / "diversity.tsv", sep="\t", dtype=str, keep_default_na=False)
    assert list(div.columns) == ["sample_id", "method", "mode", "richness", "shannon", "simpson"]
    # Hard rows present for every method
    for m in methods:
        assert not div[(div["method"] == m) & (div["mode"] == "hard")].empty
    # Soft rows present ONLY for CNN
    if "cnn" in methods:
        assert not div[(div["method"] == "cnn") & (div["mode"] == "soft")].empty
    for m in methods:
        if m != "cnn":
            assert div[(div["method"] == m) & (div["mode"] == "soft")].empty

    # Metrics schema
    metrics = pd.read_csv(out_dir / "metrics.tsv", sep="\t", dtype=str, keep_default_na=False)
    assert list(metrics.columns) == [
        "method", "rank", "subset", "n", "accuracy", "precision", "recall", "f1", "ece"
    ]

    # run_summary.json checks
    summary = json.loads((out_dir / "run_summary.json").read_text())
    assert summary["methods"] == methods
    assert summary["seed"] == 42
    assert summary["truth_provided"] is True
    assert summary["n_asvs"] == n_mock_asvs
    assert summary["n_samples"] == len(pd.read_csv(MOCK_FIXTURE / "samples.tsv", sep="\t"))
    assert set(summary["status_counts"].keys()) == set(methods)
    for m in methods:
        st = summary["status_counts"][m]
        assert st["assigned"] + st["low_confidence"] + st["unresolved"] == n_mock_asvs

    # No absolute paths in summary
    summary_str = json.dumps(summary)
    assert str(out_dir) not in summary_str
    assert str(trained_ref_dir) not in summary_str
    for f in summary["files_written"]:
        assert not Path(f).is_absolute()


def test_pipeline_without_truth(trained_ref_dir: Path, tmp_path: Path):
    """Test 2: Pipeline execution without --truth.

    metrics.tsv and novelty_metrics.json must be absent; other files present.
    """
    out_dir = tmp_path / "run_no_truth"
    run_pipeline(
        asv_fasta=MOCK_FIXTURE / "asv.fasta",
        asv_table=MOCK_FIXTURE / "asv_table.tsv",
        samples=MOCK_FIXTURE / "samples.tsv",
        reference_dir=trained_ref_dir,
        out=out_dir,
        truth=None,
        methods=["cnn"],
        seed=1,
    )
    assert (out_dir / "predictions.tsv").exists()
    assert (out_dir / "probabilities.parquet").exists()
    assert (out_dir / "diversity.tsv").exists()
    assert (out_dir / "samples.tsv").exists()
    assert (out_dir / "run_summary.json").exists()

    assert not (out_dir / "metrics.tsv").exists()
    assert not (out_dir / "novelty_metrics.json").exists()
    assert not (out_dir / "diversity_truth.tsv").exists()

    summary = json.loads((out_dir / "run_summary.json").read_text())
    assert summary["truth_provided"] is False


def test_pipeline_input_validation(trained_ref_dir: Path, tmp_path: Path):
    """Test 3: Input validation errors."""
    valid_args = dict(
        asv_fasta=MOCK_FIXTURE / "asv.fasta",
        asv_table=MOCK_FIXTURE / "asv_table.tsv",
        samples=MOCK_FIXTURE / "samples.tsv",
        reference_dir=trained_ref_dir,
        out=tmp_path / "err_out",
        methods=["cnn"],
    )

    # Missing fasta file
    with pytest.raises(FileNotFoundError, match="ASV FASTA not found"):
        run_pipeline(**{**valid_args, "asv_fasta": tmp_path / "nonexistent.fasta"})

    # Unknown method
    with pytest.raises(ValueError, match="Invalid method"):
        run_pipeline(**{**valid_args, "methods": ["unknown_method"]})

    # Empty methods
    with pytest.raises(ValueError, match="At least one method"):
        run_pipeline(**{**valid_args, "methods": []})

    # Missing model dir when CNN requested
    empty_ref = tmp_path / "empty_ref"
    empty_ref.mkdir()
    shutil.copy2(REF_FIXTURE / "reference_taxonomy.tsv", empty_ref / "reference_taxonomy.tsv")
    with pytest.raises(FileNotFoundError, match="Model directory not found"):
        run_pipeline(**{**valid_args, "reference_dir": empty_ref})

    # ASV in table but not in fasta
    bad_table_path = tmp_path / "bad_asv_table.tsv"
    table_df = pd.read_csv(MOCK_FIXTURE / "asv_table.tsv", sep="\t", dtype=str)
    bad_row = pd.DataFrame([{"asv_id": "ASV_GHOST", "sample_id": table_df["sample_id"].iloc[0], "read_count": "100"}])
    pd.concat([table_df, bad_row], ignore_index=True).to_csv(bad_table_path, sep="\t", index=False)
    with pytest.raises(ValueError, match="asv_id.*not found in asv_fasta"):
        run_pipeline(**{**valid_args, "asv_table": bad_table_path})

    # Sample in table but not in samples.tsv
    bad_samples_path = tmp_path / "bad_samples.tsv"
    samples_df = pd.read_csv(MOCK_FIXTURE / "samples.tsv", sep="\t", dtype=str)
    samples_df.iloc[:1].to_csv(bad_samples_path, sep="\t", index=False)
    with pytest.raises(ValueError, match="sample_id.*not found in samples"):
        run_pipeline(**{**valid_args, "samples": bad_samples_path})


def test_pipeline_determinism(trained_ref_dir: Path, tmp_path: Path):
    """Test 4: Determinism of pipeline execution for the same seed."""
    out1 = tmp_path / "run_seed42_1"
    out2 = tmp_path / "run_seed42_2"

    run_pipeline(
        asv_fasta=MOCK_FIXTURE / "asv.fasta",
        asv_table=MOCK_FIXTURE / "asv_table.tsv",
        samples=MOCK_FIXTURE / "samples.tsv",
        reference_dir=trained_ref_dir,
        out=out1,
        truth=MOCK_FIXTURE / "truth.tsv",
        methods=["cnn"],
        seed=42,
    )

    run_pipeline(
        asv_fasta=MOCK_FIXTURE / "asv.fasta",
        asv_table=MOCK_FIXTURE / "asv_table.tsv",
        samples=MOCK_FIXTURE / "samples.tsv",
        reference_dir=trained_ref_dir,
        out=out2,
        truth=MOCK_FIXTURE / "truth.tsv",
        methods=["cnn"],
        seed=42,
    )

    pred1 = (out1 / "predictions.tsv").read_bytes()
    pred2 = (out2 / "predictions.tsv").read_bytes()
    assert pred1 == pred2

    div1 = (out1 / "diversity.tsv").read_bytes()
    div2 = (out2 / "diversity.tsv").read_bytes()
    assert div1 == div2


def _check_valid_300dpi_png(png_path: Path) -> None:
    """Helper to verify valid PNG format and 300 DPI metadata/resolution."""
    assert png_path.is_file()
    data = png_path.read_bytes()
    # PNG signature: 89 50 4E 47 0D 0A 1A 0A
    assert data.startswith(b"\x89PNG\r\n\x1a\n")

    with Image.open(png_path) as img:
        assert img.format == "PNG"
        dpi = img.info.get("dpi")
        if dpi is not None:
            assert round(dpi[0]) == 300
        else:
            # Fallback check on minimum width
            assert img.size[0] >= 1500


def test_figures_generation(
    trained_ref_dir: Path, executed_pipeline_run: Path, tmp_path: Path
):
    """Test 5: Each figure script produces a valid 300 DPI PNG."""
    fig_dir = tmp_path / "figures"
    fig_dir.mkdir(parents=True, exist_ok=True)

    # 1. fig_accuracy_by_rank
    acc_png = fig_accuracy_by_rank.main([
        "--run-dir", str(executed_pipeline_run),
        "--out-dir", str(fig_dir),
    ])
    _check_valid_300dpi_png(acc_png)

    # 2. fig_reliability
    rel_png = fig_reliability.main([
        "--reference-dir", str(trained_ref_dir),
        "--out-dir", str(fig_dir),
    ])
    _check_valid_300dpi_png(rel_png)

    # 3. fig_novelty_umap
    umap_png = fig_novelty_umap.main([
        "--run-dir", str(executed_pipeline_run),
        "--out-dir", str(fig_dir),
    ])
    _check_valid_300dpi_png(umap_png)

    # 4. fig_diversity_hard_soft
    div_png = fig_diversity_hard_soft.main([
        "--run-dir", str(executed_pipeline_run),
        "--out-dir", str(fig_dir),
    ])
    _check_valid_300dpi_png(div_png)

    # 5. fig_completeness (using hand-made results.tsv)
    results_path = tmp_path / "test_results.tsv"
    mock_results = pd.DataFrame([
        # Classification rows (known species)
        {"fraction": "0.0", "R": "1.0", "rep": "0", "method": "cnn", "mode": "", "rank": "species", "subset": "known", "accuracy": "0.85", "f1": "0.80", "ece": "0.04", "richness_abs_err": "", "shannon_abs_err": "", "simpson_abs_err": ""},
        {"fraction": "0.0", "R": "1.0", "rep": "1", "method": "cnn", "mode": "", "rank": "species", "subset": "known", "accuracy": "0.83", "f1": "0.79", "ece": "0.05", "richness_abs_err": "", "shannon_abs_err": "", "simpson_abs_err": ""},
        {"fraction": "0.4", "R": "0.6", "rep": "0", "method": "cnn", "mode": "", "rank": "species", "subset": "known", "accuracy": "0.72", "f1": "0.68", "ece": "0.07", "richness_abs_err": "", "shannon_abs_err": "", "simpson_abs_err": ""},
        {"fraction": "0.4", "R": "0.6", "rep": "1", "method": "cnn", "mode": "", "rank": "species", "subset": "known", "accuracy": "0.70", "f1": "0.67", "ece": "0.08", "richness_abs_err": "", "shannon_abs_err": "", "simpson_abs_err": ""},
        # Diversity rows (hard & soft)
        {"fraction": "0.0", "R": "1.0", "rep": "0", "method": "cnn", "mode": "hard", "rank": "", "subset": "", "accuracy": "", "f1": "", "ece": "", "richness_abs_err": "2.0", "shannon_abs_err": "0.25", "simpson_abs_err": "0.03"},
        {"fraction": "0.0", "R": "1.0", "rep": "1", "method": "cnn", "mode": "hard", "rank": "", "subset": "", "accuracy": "", "f1": "", "ece": "", "richness_abs_err": "2.5", "shannon_abs_err": "0.30", "simpson_abs_err": "0.04"},
        {"fraction": "0.0", "R": "1.0", "rep": "0", "method": "cnn", "mode": "soft", "rank": "", "subset": "", "accuracy": "", "f1": "", "ece": "", "richness_abs_err": "1.5", "shannon_abs_err": "0.15", "simpson_abs_err": "0.02"},
        {"fraction": "0.0", "R": "1.0", "rep": "1", "method": "cnn", "mode": "soft", "rank": "", "subset": "", "accuracy": "", "f1": "", "ece": "", "richness_abs_err": "1.8", "shannon_abs_err": "0.18", "simpson_abs_err": "0.025"},
        {"fraction": "0.4", "R": "0.6", "rep": "0", "method": "cnn", "mode": "hard", "rank": "", "subset": "", "accuracy": "", "f1": "", "ece": "", "richness_abs_err": "5.0", "shannon_abs_err": "0.65", "simpson_abs_err": "0.08"},
        {"fraction": "0.4", "R": "0.6", "rep": "1", "method": "cnn", "mode": "hard", "rank": "", "subset": "", "accuracy": "", "f1": "", "ece": "", "richness_abs_err": "5.2", "shannon_abs_err": "0.70", "simpson_abs_err": "0.09"},
        {"fraction": "0.4", "R": "0.6", "rep": "0", "method": "cnn", "mode": "soft", "rank": "", "subset": "", "accuracy": "", "f1": "", "ece": "", "richness_abs_err": "3.5", "shannon_abs_err": "0.45", "simpson_abs_err": "0.05"},
        {"fraction": "0.4", "R": "0.6", "rep": "1", "method": "cnn", "mode": "soft", "rank": "", "subset": "", "accuracy": "", "f1": "", "ece": "", "richness_abs_err": "3.8", "shannon_abs_err": "0.50", "simpson_abs_err": "0.06"},
    ])
    mock_results.to_csv(results_path, sep="\t", index=False)
    comp_png = fig_completeness.main([
        "--results", str(results_path),
        "--out-dir", str(fig_dir),
    ])
    _check_valid_300dpi_png(comp_png)


def test_figures_missing_optional_inputs(tmp_path: Path):
    """Test 6: Missing optional inputs to figure scripts raise clear errors."""
    empty_dir = tmp_path / "empty_dir"
    empty_dir.mkdir()

    # fig_accuracy_by_rank missing metrics.tsv
    with pytest.raises(FileNotFoundError, match="Metrics file not found"):
        fig_accuracy_by_rank.main(["--run-dir", str(empty_dir)])

    # fig_reliability missing model or temperature.json
    with pytest.raises(FileNotFoundError, match="Model directory not found|temperature.json not found"):
        fig_reliability.main(["--reference-dir", str(empty_dir)])

    # fig_novelty_umap missing novelty_umap.tsv
    with pytest.raises(FileNotFoundError, match="novelty_umap.tsv not found"):
        fig_novelty_umap.main(["--run-dir", str(empty_dir)])

    # fig_diversity_hard_soft missing diversity.tsv
    with pytest.raises(FileNotFoundError, match="diversity.tsv not found"):
        fig_diversity_hard_soft.main(["--run-dir", str(empty_dir)])

    # fig_completeness missing results.tsv
    with pytest.raises(FileNotFoundError, match="Completeness results file not found"):
        fig_completeness.main(["--results", str(empty_dir / "nonexistent.tsv")])
