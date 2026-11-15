"""tests/test_diversity.py

Unit and integration tests for src.diversity.metrics.
Runs on CPU, finishes < 60 s, never touches the network or data/.
"""

from __future__ import annotations

import itertools
import math
import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest

from src.diversity.metrics import (
    compute_diversity,
    expected_count_diversity,
    richness,
    shannon,
    simpson,
)

FIXTURE_DIR = Path("tests/fixtures")


# ===========================================================================
# 1. [10, 10]: shannon == ln 2, simpson == 0.5, richness == 2
# ===========================================================================
def test_pure_metrics_equal_pair() -> None:
    counts = [10, 10]
    assert richness(counts) == 2
    assert shannon(counts) == pytest.approx(math.log(2), abs=1e-12)
    assert simpson(counts) == pytest.approx(0.5, abs=1e-12)


# ===========================================================================
# 2. [1, 1, 1, 1]: shannon == ln 4, simpson == 0.75
# ===========================================================================
def test_pure_metrics_four_equal() -> None:
    counts = [1, 1, 1, 1]
    assert richness(counts) == 4
    assert shannon(counts) == pytest.approx(math.log(4), abs=1e-12)
    assert simpson(counts) == pytest.approx(0.75, abs=1e-12)


# ===========================================================================
# 3. Single species [5]: richness 1, shannon 0.0, simpson 0.0 (no -0.0)
# ===========================================================================
def test_pure_metrics_single_species() -> None:
    counts = [5]
    assert richness(counts) == 1
    sh = shannon(counts)
    si = simpson(counts)
    assert sh == 0.0
    assert si == 0.0
    # Strict IEEE-754 check: sign bit must be positive (not -0.0)
    assert math.copysign(1.0, sh) == 1.0
    assert math.copysign(1.0, si) == 1.0


# ===========================================================================
# 4. Empty and all-zero input: 0 / 0.0 / 0.0, no NaN
# ===========================================================================
@pytest.mark.parametrize("counts", [[], [0], [0, 0, 0]])
def test_pure_metrics_empty_and_zeros(counts: list[float]) -> None:
    r = richness(counts)
    sh = shannon(counts)
    si = simpson(counts)
    assert r == 0
    assert sh == 0.0
    assert si == 0.0
    assert not math.isnan(sh)
    assert not math.isnan(si)
    assert math.copysign(1.0, sh) == 1.0
    assert math.copysign(1.0, si) == 1.0


# ===========================================================================
# 5. Hard mode ignores low_confidence, unresolved and non-species ranks
# ===========================================================================
def test_hard_mode_ignores_low_confidence_and_unresolved(tmp_path: Path) -> None:
    asv_table = tmp_path / "asv_table.tsv"
    asv_table.write_text(
        "asv_id\tsample_id\tread_count\n"
        "asv_1\tS01\t100\n"
        "asv_2\tS01\t200\n"
        "asv_3\tS01\t300\n"
        "asv_4\tS01\t400\n",
        encoding="utf-8",
    )

    predictions = tmp_path / "predictions.tsv"
    predictions.write_text(
        "asv_id\tmethod\tpredicted_taxon\trank\tconfidence\tstatus\tcluster_id\n"
        "asv_1\tcnn\tSpecies one\tspecies\t0.95\tassigned\t\n"
        "asv_2\tcnn\tGenus two\tgenus\t0.75\tlow_confidence\t\n"
        "asv_3\tcnn\t\tunresolved\t0.20\tunresolved\t\n"
        "asv_4\tcnn\tFamily four\tfamily\t0.80\tassigned\t\n",
        encoding="utf-8",
    )

    out_path = tmp_path / "diversity.tsv"
    compute_diversity(asv_table, predictions, out_path)

    df = pd.read_csv(out_path, sep="\t")
    assert len(df) == 1
    row = df.iloc[0]
    assert row["sample_id"] == "S01"
    assert row["method"] == "cnn"
    assert row["mode"] == "hard"
    # Only asv_1 should be counted: single species -> richness 1, shannon 0.0, simpson 0.0
    assert int(row["richness"]) == 1
    assert row["shannon"] == 0.0
    assert row["simpson"] == 0.0


# ===========================================================================
# 6. Hard mode aggregates two ASVs mapping to the same species
# ===========================================================================
def test_hard_mode_aggregates_same_species(tmp_path: Path) -> None:
    asv_table = tmp_path / "asv_table.tsv"
    asv_table.write_text(
        "asv_id\tsample_id\tread_count\n"
        "asv_1\tS01\t100\n"
        "asv_2\tS01\t200\n",
        encoding="utf-8",
    )

    # Both ASVs map to the same species
    predictions = tmp_path / "predictions.tsv"
    predictions.write_text(
        "asv_id\tmethod\tpredicted_taxon\trank\tconfidence\tstatus\tcluster_id\n"
        "asv_1\tcnn\tSpecies one\tspecies\t0.99\tassigned\t\n"
        "asv_2\tcnn\tSpecies one\tspecies\t0.98\tassigned\t\n",
        encoding="utf-8",
    )

    out_path = tmp_path / "diversity.tsv"
    compute_diversity(asv_table, predictions, out_path)

    df = pd.read_csv(out_path, sep="\t")
    assert len(df) == 1
    row = df.iloc[0]
    # Aggregated to 1 distinct species with total read_count=300
    assert int(row["richness"]) == 1
    assert row["shannon"] == 0.0
    assert row["simpson"] == 0.0


# ===========================================================================
# 7. Soft hand example:
#    ASV1 100 reads P(A)=0.8, P(B)=0.2; ASV2 50 reads P(B)=0.6, P(C)=0.4
#    E[A]=80, E[B]=50, E[C]=20; check E, p, Shannon, Simpson to 1e-9.
# ===========================================================================
def test_soft_hand_example(tmp_path: Path) -> None:
    asv_table = tmp_path / "asv_table.tsv"
    asv_table.write_text(
        "asv_id\tsample_id\tread_count\n"
        "asv_1\tS01\t100\n"
        "asv_2\tS01\t50\n",
        encoding="utf-8",
    )

    predictions = tmp_path / "predictions.tsv"
    predictions.write_text(
        "asv_id\tmethod\tpredicted_taxon\trank\tconfidence\tstatus\tcluster_id\n"
        "asv_1\tcnn\tTaxon A\tspecies\t0.8\tassigned\t\n"
        "asv_2\tcnn\tTaxon B\tspecies\t0.6\tassigned\t\n",
        encoding="utf-8",
    )

    prob_df = pd.DataFrame(
        [
            {"asv_id": "asv_1", "taxon": "Taxon A", "prob": 0.8},
            {"asv_id": "asv_1", "taxon": "Taxon B", "prob": 0.2},
            {"asv_id": "asv_2", "taxon": "Taxon B", "prob": 0.6},
            {"asv_id": "asv_2", "taxon": "Taxon C", "prob": 0.4},
        ]
    )
    prob_path = tmp_path / "probabilities.parquet"
    prob_df.to_parquet(prob_path)

    out_path = tmp_path / "diversity.tsv"
    compute_diversity(asv_table, predictions, out_path, probabilities=prob_path, seed=0, n_draws=50_000)

    df = pd.read_csv(out_path, sep="\t")
    soft_row = df[(df["mode"] == "soft") & (df["method"] == "cnn")].iloc[0]

    # exact expectation by enumerating the 4 joint assignments of (ASV1, ASV2)
    exp_h = exp_d = 0.0
    for (t1, p1), (t2, p2) in itertools.product([("A", 0.8), ("B", 0.2)], [("B", 0.6), ("C", 0.4)]):
        counts: dict[str, float] = {}
        counts[t1] = counts.get(t1, 0) + 100
        counts[t2] = counts.get(t2, 0) + 50
        exp_h += p1 * p2 * shannon(list(counts.values()))
        exp_d += p1 * p2 * simpson(list(counts.values()))

    # expected richness: P(A) = 0.8, P(B) = 1 - 0.8 * 0.4 = 0.68, P(C) = 0.4  ->  1.88 (analytic)
    assert soft_row["richness"] == pytest.approx(1.88, abs=1e-9)
    assert exp_h == pytest.approx(0.560132, abs=1e-5)
    assert soft_row["shannon"] == pytest.approx(exp_h, abs=0.01)  # Monte Carlo, 50k draws
    assert soft_row["simpson"] == pytest.approx(exp_d, abs=0.01)
    # Shannon of the expected counts E[n_j] = (80, 50, 20) is higher (0.970) than the expected Shannon (0.560)
    old = expected_count_diversity(asv_table, prob_path).iloc[0]
    assert old["shannon"] == pytest.approx(shannon([80, 50, 20]), abs=1e-9) and old["shannon"] > exp_h


# ===========================================================================
# 8. Soft richness = expected richness: independent of read depth, equal to hard
#    richness for a fully confident model, never above the number of ASVs
# ===========================================================================
def _soft_setup(tmp_path: Path, counts: list[int], probs: list[dict], taxa: list[str]) -> pd.DataFrame:
    asv_table = tmp_path / "asv_table.tsv"
    asv_table.write_text("asv_id\tsample_id\tread_count\n"
                         + "".join(f"asv_{i}\tS01\t{c}\n" for i, c in enumerate(counts)), encoding="utf-8")
    predictions = tmp_path / "predictions.tsv"
    predictions.write_text(
        "asv_id\tmethod\tpredicted_taxon\trank\tconfidence\tstatus\tcluster_id\n"
        + "".join(f"asv_{i}\tcnn\t{t}\tspecies\t0.9\tassigned\t\n" for i, t in enumerate(taxa)), encoding="utf-8")
    rows = [{"asv_id": f"asv_{i}", "taxon": k, "prob": v} for i, p in enumerate(probs) for k, v in p.items()]
    prob_path = tmp_path / "probabilities.parquet"
    pd.DataFrame(rows).to_parquet(prob_path)
    out = tmp_path / "diversity.tsv"
    compute_diversity(asv_table, predictions, out, probabilities=prob_path)
    return pd.read_csv(out, sep="\t")


def test_richness_min_count_pure_function() -> None:
    assert richness([0.99], min_count=1.0) == 0
    assert richness([1.0], min_count=1.0) == 1


def test_soft_richness_independent_of_read_depth(tmp_path: Path) -> None:
    probs = [{"A": 0.9, "B": 0.1}, {"B": 0.5, "C": 0.5}]
    r = []
    for scale, sub in ((1, "a"), (1000, "b")):
        (tmp_path / sub).mkdir()
        df = _soft_setup(tmp_path / sub, [10 * scale, 5 * scale], probs, ["A", "B"])
        r.append(df[df["mode"] == "soft"].iloc[0]["richness"])
    assert r[0] == pytest.approx(r[1], abs=1e-12)
    assert r[0] == pytest.approx(0.9 + (1 - 0.9 * 0.5) + 0.5, abs=1e-9)  # P(A) + P(B) + P(C) = 1.95
    assert r[0] <= 2  # never above the number of ASVs


def test_soft_equals_hard_for_confident_model(tmp_path: Path) -> None:
    df = _soft_setup(tmp_path, [30, 20, 10], [{"A": 1.0}, {"B": 1.0}, {"A": 1.0}], ["A", "B", "A"])
    hard = df[df["mode"] == "hard"].iloc[0]
    soft = df[df["mode"] == "soft"].iloc[0]
    assert hard["richness"] == 2 and soft["richness"] == pytest.approx(2.0, abs=1e-12)
    assert soft["shannon"] == pytest.approx(hard["shannon"], abs=1e-12)
    assert soft["simpson"] == pytest.approx(hard["simpson"], abs=1e-12)
    assert "2.0" not in (tmp_path / "diversity.tsv").read_text().split("\n")[1]  # hard row stays an integer


def test_soft_is_seeded_and_reproducible(tmp_path: Path) -> None:
    probs = [{"A": 0.6, "B": 0.4}, {"B": 0.5, "C": 0.5}, {"A": 0.3, "C": 0.7}]
    asv, pred, prob = tmp_path / "a.tsv", tmp_path / "p.tsv", tmp_path / "pr.parquet"
    asv.write_text("asv_id\tsample_id\tread_count\n" + "".join(f"asv_{i}\tS01\t{c}\n" for i, c in enumerate([40, 25, 10])))
    pred.write_text("asv_id\tmethod\tpredicted_taxon\trank\tconfidence\tstatus\tcluster_id\n"
                    + "".join(f"asv_{i}\tcnn\t{t}\tspecies\t0.6\tassigned\t\n" for i, t in enumerate("ABC")))
    pd.DataFrame([{"asv_id": f"asv_{i}", "taxon": k, "prob": v} for i, p in enumerate(probs) for k, v in p.items()]).to_parquet(prob)

    def soft(seed: int) -> list:
        out = tmp_path / f"d{seed}.tsv"
        compute_diversity(asv, pred, out, probabilities=prob, seed=seed, n_draws=50)
        return pd.read_csv(out, sep="\t").query("mode == 'soft'")[["richness", "shannon", "simpson"]].iloc[0].tolist()

    assert soft(0) == soft(0)
    assert soft(0) != soft(1)  # a different seed changes the Monte Carlo draws
    assert soft(0)[0] == soft(1)[0]  # richness is analytic, independent of the seed


# ===========================================================================
# ===========================================================================
# 9. Output has exactly expected columns; allowed method/mode; integer richness
# ===========================================================================
def test_output_schema_and_types(tmp_path: Path) -> None:
    asv_table = tmp_path / "asv_table.tsv"
    asv_table.write_text(
        "asv_id\tsample_id\tread_count\n"
        "asv_1\tS01\t50\n",
        encoding="utf-8",
    )

    predictions = tmp_path / "predictions.tsv"
    predictions.write_text(
        "asv_id\tmethod\tpredicted_taxon\trank\tconfidence\tstatus\tcluster_id\n"
        "asv_1\tcnn\tSpecies one\tspecies\t0.99\tassigned\t\n",
        encoding="utf-8",
    )

    out_path = tmp_path / "diversity.tsv"
    compute_diversity(asv_table, predictions, out_path)

    raw_text = out_path.read_text(encoding="utf-8")
    assert "\r" not in raw_text  # only \n endings

    df = pd.read_csv(out_path, sep="\t", keep_default_na=False)
    expected_cols = ["sample_id", "method", "mode", "richness", "shannon", "simpson"]
    assert list(df.columns) == expected_cols

    assert set(df["method"].unique()).issubset({"cnn", "mmseqs2", "blast", "truth"})
    assert set(df["mode"].unique()).issubset({"hard", "soft"})

    # Validate richness values are non-negative integers
    assert pd.api.types.is_integer_dtype(df["richness"])
    for r in df["richness"]:
        assert r >= 0


# ===========================================================================
# 10. Multiple samples and methods in one file:
#     row count, sort order, soft rows only for cnn, none when probabilities is None
# ===========================================================================
def test_multiple_samples_and_methods(tmp_path: Path) -> None:
    asv_table = tmp_path / "asv_table.tsv"
    asv_table.write_text(
        "asv_id\tsample_id\tread_count\n"
        "asv_1\tS01\t100\n"
        "asv_2\tS02\t200\n",
        encoding="utf-8",
    )

    # 2 methods: cnn and mmseqs2
    predictions = tmp_path / "predictions.tsv"
    predictions.write_text(
        "asv_id\tmethod\tpredicted_taxon\trank\tconfidence\tstatus\tcluster_id\n"
        "asv_1\tcnn\tSpecies one\tspecies\t0.9\tassigned\t\n"
        "asv_2\tcnn\tSpecies two\tspecies\t0.9\tassigned\t\n"
        "asv_1\tmmseqs2\tSpecies one\tspecies\t0.9\tassigned\t\n"
        "asv_2\tmmseqs2\tSpecies two\tspecies\t0.9\tassigned\t\n",
        encoding="utf-8",
    )

    # Without probabilities: 2 samples * 2 methods = 4 hard rows
    out_no_prob = tmp_path / "div_no_prob.tsv"
    compute_diversity(asv_table, predictions, out_no_prob, probabilities=None)
    df_no_prob = pd.read_csv(out_no_prob, sep="\t")
    assert len(df_no_prob) == 4
    assert set(df_no_prob["mode"].unique()) == {"hard"}

    # With probabilities: + 2 soft rows (only for cnn) = 6 rows total
    prob_df = pd.DataFrame(
        [
            {"asv_id": "asv_1", "taxon": "Species one", "prob": 1.0},
            {"asv_id": "asv_2", "taxon": "Species two", "prob": 1.0},
        ]
    )
    prob_path = tmp_path / "probabilities.parquet"
    prob_df.to_parquet(prob_path)

    out_with_prob = tmp_path / "div_with_prob.tsv"
    compute_diversity(asv_table, predictions, out_with_prob, probabilities=prob_path)
    df_with_prob = pd.read_csv(out_with_prob, sep="\t")
    assert len(df_with_prob) == 6

    # Verify soft rows are only for method "cnn"
    soft_df = df_with_prob[df_with_prob["mode"] == "soft"]
    assert len(soft_df) == 2
    assert set(soft_df["method"].unique()) == {"cnn"}

    # Verify sort order: sample_id asc, method asc, mode (hard before soft)
    expected_order = [
        ("S01", "cnn", "hard"),
        ("S01", "cnn", "soft"),
        ("S01", "mmseqs2", "hard"),
        ("S02", "cnn", "hard"),
        ("S02", "cnn", "soft"),
        ("S02", "mmseqs2", "hard"),
    ]
    actual_order = list(zip(df_with_prob["sample_id"], df_with_prob["method"], df_with_prob["mode"]))
    assert actual_order == expected_order


# ===========================================================================
# 11. A sample with no assigned reads still gets a 0 / 0.0 / 0.0 row
# ===========================================================================
def test_sample_with_no_assigned_reads(tmp_path: Path) -> None:
    asv_table = tmp_path / "asv_table.tsv"
    asv_table.write_text(
        "asv_id\tsample_id\tread_count\n"
        "asv_1\tS01\t100\n"
        "asv_2\tS02\t200\n",
        encoding="utf-8",
    )

    # S02 only has unresolved reads
    predictions = tmp_path / "predictions.tsv"
    predictions.write_text(
        "asv_id\tmethod\tpredicted_taxon\trank\tconfidence\tstatus\tcluster_id\n"
        "asv_1\tcnn\tSpecies one\tspecies\t0.99\tassigned\t\n"
        "asv_2\tcnn\t\tunresolved\t0.10\tunresolved\t\n",
        encoding="utf-8",
    )

    out_path = tmp_path / "diversity.tsv"
    compute_diversity(asv_table, predictions, out_path)

    df = pd.read_csv(out_path, sep="\t")
    s02_row = df[df["sample_id"] == "S02"].iloc[0]
    assert int(s02_row["richness"]) == 0
    assert s02_row["shannon"] == 0.0
    assert s02_row["simpson"] == 0.0


# ===========================================================================
# 12. Fixture integration (read-only):
#     Build predictions from tests/fixtures/mock/truth.tsv (method "truth",
#     rank "species", status "assigned", confidence 1.0, cluster_id empty),
#     run compute_diversity on tests/fixtures/mock/asv_table.tsv,
#     compare hard rows to tests/fixtures/mock/diversity_truth.tsv with
#     pytest.approx (abs 1e-9).
# ===========================================================================
def test_fixture_integration(tmp_path: Path) -> None:
    mock_dir = FIXTURE_DIR / "mock"
    truth_tsv = mock_dir / "truth.tsv"
    asv_table = mock_dir / "asv_table.tsv"
    diversity_truth = mock_dir / "diversity_truth.tsv"

    assert truth_tsv.is_file(), f"Missing {truth_tsv}"
    assert asv_table.is_file(), f"Missing {asv_table}"
    assert diversity_truth.is_file(), f"Missing {diversity_truth}"

    truth_df = pd.read_csv(truth_tsv, sep="\t", dtype=str)
    predictions = pd.DataFrame(
        {
            "asv_id": truth_df["asv_id"],
            "method": "truth",
            "predicted_taxon": truth_df["species"],
            "rank": "species",
            "confidence": "1.0",
            "status": "assigned",
            "cluster_id": "",
        }
    )
    pred_path = tmp_path / "predictions.tsv"
    predictions.to_csv(pred_path, sep="\t", index=False, lineterminator="\n")

    out_path = tmp_path / "diversity.tsv"
    compute_diversity(asv_table, pred_path, out_path)

    res_df = pd.read_csv(out_path, sep="\t")
    expected_df = pd.read_csv(diversity_truth, sep="\t")

    assert len(res_df) == len(expected_df)
    for (_, res_row), (_, exp_row) in zip(res_df.iterrows(), expected_df.iterrows()):
        assert res_row["sample_id"] == exp_row["sample_id"]
        assert res_row["method"] == exp_row["method"]
        assert res_row["mode"] == exp_row["mode"]
        assert int(res_row["richness"]) == int(exp_row["richness"])
        assert float(res_row["shannon"]) == pytest.approx(float(exp_row["shannon"]), abs=1e-9)
        assert float(res_row["simpson"]) == pytest.approx(float(exp_row["simpson"]), abs=1e-9)


# ===========================================================================
# 13. Invalid input raises clear errors
# ===========================================================================
def test_invalid_input_missing_asv_column(tmp_path: Path) -> None:
    # Missing read_count
    asv_table = tmp_path / "asv_bad.tsv"
    asv_table.write_text("asv_id\tsample_id\nasv_1\tS01\n", encoding="utf-8")

    predictions = tmp_path / "pred.tsv"
    predictions.write_text(
        "asv_id\tmethod\tpredicted_taxon\trank\tconfidence\tstatus\tcluster_id\n"
        "asv_1\tcnn\tSpecies one\tspecies\t0.9\tassigned\t\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="missing required columns.*read_count"):
        compute_diversity(asv_table, predictions, tmp_path / "out.tsv")


def test_invalid_input_negative_read_count(tmp_path: Path) -> None:
    asv_table = tmp_path / "asv_neg.tsv"
    asv_table.write_text(
        "asv_id\tsample_id\tread_count\nasv_1\tS01\t-5\n",
        encoding="utf-8",
    )

    predictions = tmp_path / "pred.tsv"
    predictions.write_text(
        "asv_id\tmethod\tpredicted_taxon\trank\tconfidence\tstatus\tcluster_id\n"
        "asv_1\tcnn\tSpecies one\tspecies\t0.9\tassigned\t\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="negative values"):
        compute_diversity(asv_table, predictions, tmp_path / "out.tsv")


def test_invalid_input_probabilities_without_cnn(tmp_path: Path) -> None:
    asv_table = tmp_path / "asv_table.tsv"
    asv_table.write_text(
        "asv_id\tsample_id\tread_count\nasv_1\tS01\t10\n",
        encoding="utf-8",
    )

    # Predictions only has mmseqs2
    predictions = tmp_path / "pred.tsv"
    predictions.write_text(
        "asv_id\tmethod\tpredicted_taxon\trank\tconfidence\tstatus\tcluster_id\n"
        "asv_1\tmmseqs2\tSpecies one\tspecies\t0.9\tassigned\t\n",
        encoding="utf-8",
    )

    prob_df = pd.DataFrame([{"asv_id": "asv_1", "taxon": "Species one", "prob": 1.0}])
    prob_path = tmp_path / "prob.parquet"
    prob_df.to_parquet(prob_path)

    with pytest.raises(ValueError, match="cnn.*absent"):
        compute_diversity(asv_table, predictions, tmp_path / "out.tsv", probabilities=prob_path)


# ===========================================================================
# 14. CLI entrypoint invocation test
# ===========================================================================
def test_cli_execution(tmp_path: Path) -> None:
    asv_table = tmp_path / "asv_table.tsv"
    asv_table.write_text(
        "asv_id\tsample_id\tread_count\nasv_1\tS01\t100\n",
        encoding="utf-8",
    )

    predictions = tmp_path / "pred.tsv"
    predictions.write_text(
        "asv_id\tmethod\tpredicted_taxon\trank\tconfidence\tstatus\tcluster_id\n"
        "asv_1\tcnn\tSpecies one\tspecies\t0.99\tassigned\t\n",
        encoding="utf-8",
    )

    out_path = tmp_path / "cli_diversity.tsv"

    cmd = [
        sys.executable,
        "-m",
        "src.diversity.metrics",
        "--asv-table",
        str(asv_table),
        "--predictions",
        str(predictions),
        "--out",
        str(out_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=True)
    assert res.returncode == 0
    assert out_path.is_file()
    df = pd.read_csv(out_path, sep="\t")
    assert len(df) == 1
    assert df.iloc[0]["richness"] == 1
