import logging
from pathlib import Path

import pandas as pd
import pytest

from src.evaluation.metrics import evaluate, predicted_lineage

PRED_COLS = ["asv_id", "method", "predicted_taxon", "rank", "confidence", "status", "cluster_id"]
TAX = pd.DataFrame([("a1", "G1 a", "G1", "F1", "O", "C"), ("a2", "G1 b", "G1", "F1", "O", "C"),
                    ("a3", "G2 c", "G2", "F1", "O", "C"), ("a4", "G3 d", "G3", "F2", "O", "C")],
                   columns=["accession", "species", "genus", "family", "order", "class"])


def _write(tmp_path: Path, pred: list, truth: list) -> tuple[Path, Path, Path]:
    pd.DataFrame(pred, columns=PRED_COLS).to_csv(tmp_path / "p.tsv", sep="\t", index=False)
    pd.DataFrame(truth, columns=["asv_id", "species", "genus", "family", "in_reference"]).to_csv(tmp_path / "t.tsv", sep="\t", index=False)
    TAX.to_csv(tmp_path / "tax.tsv", sep="\t", index=False)
    return tmp_path / "p.tsv", tmp_path / "t.tsv", tmp_path / "tax.tsv"


def _six(tmp_path: Path):
    truth = [("t1", "G1 a", "G1", "F1", "true"), ("t2", "G1 b", "G1", "F1", "true"),
             ("t3", "G2 c", "G2", "F1", "true"), ("t4", "G3 d", "G3", "F2", "true"),
             ("n1", "G1 z", "G1", "F1", "false"), ("n2", "G9 y", "G9", "F9", "false")]
    pred = [("t1", "cnn", "G1 a", "species", "0.9", "assigned", ""),        # right at all ranks
            ("t2", "cnn", "G1 a", "species", "0.8", "assigned", ""),        # wrong species, right genus/family
            ("t3", "cnn", "G2", "genus", "0.8", "low_confidence", ""),      # genus call: right genus/family, no species
            ("t4", "cnn", "F1", "family", "0.7", "low_confidence", ""),     # wrong family
            ("n1", "cnn", "G1 a", "species", "0.8", "assigned", ""),        # novel named as a known species
            ("n2", "cnn", "", "unresolved", "0.2", "unresolved", "")]
    return _write(tmp_path, pred, truth)


def test_predicted_lineage_by_rank():
    pred = pd.DataFrame({"predicted_taxon": ["G1 a", "G2", "F2", "", "Nope x"], "rank": ["species", "genus", "family", "unresolved", "species"]})
    lin = predicted_lineage(pred, TAX)
    assert lin.values.tolist() == [["G1 a", "G1", "F1"], ["", "G2", "F1"], ["", "", "F2"], ["", "", ""], ["Nope x", "", ""]]


def test_six_asv_hand_example(tmp_path, caplog):
    p, t, tax = _six(tmp_path)
    with caplog.at_level(logging.INFO):
        out = evaluate(p, t, tax, tmp_path / "metrics.tsv")
    m = pd.read_csv(out, sep="\t").set_index(["method", "rank", "subset"])
    assert list(pd.read_csv(out, sep="\t").columns) == ["method", "rank", "subset", "n", "accuracy", "precision", "recall", "f1", "ece"]
    acc = lambda r, s: m.loc[("cnn", r, s), "accuracy"]  # noqa: E731
    # known: t1..t4; a genus call is right at genus and family but not at species
    assert (acc("species", "known"), acc("genus", "known"), acc("family", "known")) == (0.25, 0.75, 0.75)
    assert (acc("species", "novel"), acc("genus", "novel"), acc("family", "novel")) == (0.0, 0.5, 0.5)
    assert (acc("species", "all"), acc("genus", "all"), acc("family", "all")) == pytest.approx((1 / 6, 4 / 6, 4 / 6))
    assert m.loc[("cnn", "species", "known"), "n"] == 4 and m.loc[("cnn", "species", "all"), "n"] == 6
    # macro metrics, species/known: true taxa {G1 a, G1 b, G2 c, G3 d}; predictions [G1 a, G1 a, none, none]
    k = m.loc[("cnn", "species", "known")]
    assert k["recall"] == pytest.approx(0.25) and k["precision"] == pytest.approx(0.125) and k["f1"] == pytest.approx(1 / 6)
    assert any("50.0% of 2 novel ASVs wrongly assigned at species level" in r.message for r in caplog.records)


def test_ece_only_for_cnn_species_known(tmp_path):
    p, t, tax = _six(tmp_path)
    m = pd.read_csv(evaluate(p, t, tax, tmp_path / "m.tsv"), sep="\t")
    assert m["ece"].notna().sum() == 1
    assert m.loc[m["ece"].notna(), ["method", "rank", "subset"]].iloc[0].tolist() == ["cnn", "species", "known"]


def test_ece_calibrated_toy_is_zero(tmp_path):
    # 10 known species calls at confidence 0.9, nine right: perfectly calibrated
    truth = [(f"t{i}", "G1 a", "G1", "F1", "true") for i in range(10)]
    pred = [(f"t{i}", "cnn", "G1 a" if i < 9 else "G1 b", "species", "0.9", "assigned", "") for i in range(10)]
    m = pd.read_csv(evaluate(*_write(tmp_path, pred, truth)[:3], tmp_path / "m.tsv"), sep="\t")
    assert m["ece"].dropna().iloc[0] == pytest.approx(0.0, abs=1e-12)


def test_missing_prediction_counts_as_no_call_and_multiple_methods(tmp_path):
    truth = [("t1", "G1 a", "G1", "F1", "true"), ("t2", "G2 c", "G2", "F1", "true")]
    pred = [("t1", "cnn", "G1 a", "species", "0.9", "assigned", ""), ("t2", "cnn", "G2 c", "species", "0.9", "assigned", ""),
            ("t1", "blast", "G1 a", "species", "0.99", "assigned", "")]  # blast has no row for t2
    m = pd.read_csv(evaluate(*_write(tmp_path, pred, truth)[:3], tmp_path / "m.tsv"), sep="\t").set_index(["method", "rank", "subset"])
    assert m.loc[("cnn", "species", "all"), "accuracy"] == 1.0
    assert m.loc[("blast", "species", "all"), "accuracy"] == 0.5 and m.loc[("blast", "species", "all"), "n"] == 2
    assert pd.isna(m.loc[("blast", "species", "known"), "ece"])  # ece only for cnn


def test_ece_with_probabilities_uses_all_known_asvs(tmp_path):
    p, t, tax = _six(tmp_path)
    pd.DataFrame([("t1", "G1 a", 0.9), ("t2", "G1 b", 0.6), ("t3", "G2 c", 0.6), ("t4", "G3 d", 0.5)],
                 columns=["asv_id", "taxon", "prob"]).to_parquet(tmp_path / "pr.parquet")
    m = pd.read_csv(evaluate(p, t, tax, tmp_path / "m.tsv", probabilities=tmp_path / "pr.parquet"), sep="\t")
    e = m.loc[m["ece"].notna(), "ece"].iloc[0]
    # all four top species are right (accuracy 1 in every bin): ECE = mean of (1 - prob) = (0.1 + 0.4 + 0.4 + 0.5) / 4
    assert e == pytest.approx(0.25 * 0.1 + 0.25 * 0.4 + 0.25 * 0.4 + 0.25 * 0.5)
