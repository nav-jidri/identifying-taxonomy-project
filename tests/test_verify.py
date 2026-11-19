import json
import shutil
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from src.models import train as train_mod
from src.models.verify import best_identity, classify, tune_identity, verify_rows

FIX = Path(__file__).parent / "fixtures"
SPECIES = ["a1", "a2", "b1", "c1"]
GENUS_OF, GENERA = np.array([0, 0, 1, 2]), ["A", "B", "C"]
FAMILY_OF, FAMILIES = np.array([0, 0, 0, 1]), ["F0", "F1"]


def _rows(probs, best, id_min=0.98, tau=0.7, tg=0.5, tf=0.5):
    ids = [f"q{i}" for i in range(len(probs))]
    out = verify_rows(ids, np.array(probs), SPECIES, GENUS_OF, GENERA, FAMILY_OF, FAMILIES, tau, tg, tf,
                      dict(zip(ids, best)), id_min)
    return [(r[2], r[3], round(r[4], 3), r[5]) for r in out]


def test_best_identity_needs_coverage_and_the_called_species():
    hits = pd.DataFrame({"query": ["q0", "q0", "q1", "q2"], "target": ["x1", "x2", "x3", "x1"],
                         "pident": [99.0, 97.0, 99.5, 99.9], "alnlen": [170, 170, 100, 170], "qlen": [170] * 4,
                         "bits": [1.0] * 4})
    acc = {"x1": "S one", "x2": "S one", "x3": "S two"}
    best = best_identity(hits, acc, {"q0": "S one", "q1": "S two", "q2": "S two", "q3": "S one"})
    # q0: best of 99 / 97; q1: coverage 100/170 < 0.9; q2: hit is another species; q3: no hit at all
    assert best == {"q0": 0.99, "q1": 0.0, "q2": 0.0, "q3": 0.0}


def test_verified_call_is_kept():
    assert _rows([[0.8, 0.1, 0.05, 0.05]], [0.995]) == [("a1", "species", 0.8, "assigned")]


def test_unverified_call_is_downgraded_to_genus():
    # species a1 (0.6 < tau 0.7 would not be a call), so use 0.75: genus A sums to 0.9 >= tau_genus
    assert _rows([[0.75, 0.15, 0.05, 0.05]], [0.96]) == [("A", "genus", 0.9, "low_confidence")]


def test_no_hit_falls_back_and_can_be_unresolved():
    # no hit: genus A 0.78 < tau_genus 0.8 -> family F0 0.95 >= tau_family
    assert _rows([[0.72, 0.06, 0.17, 0.05]], [0.0], tg=0.8) == [("F0", "family", 0.95, "low_confidence")]
    # nothing reaches the family threshold either
    assert _rows([[0.72, 0.06, 0.17, 0.05]], [0.0], tg=0.99, tf=0.99) == [("", "unresolved", 0.95, "unresolved")]


def test_genus_family_and_unresolved_calls_are_unchanged():
    out = _rows([[0.4, 0.4, 0.1, 0.1], [0.3, 0.1, 0.3, 0.3]], [0.0, 0.0], tg=0.8, tf=0.9)
    assert out == [("A", "genus", 0.8, "low_confidence"), ("", "unresolved", 0.7, "unresolved")]


@pytest.mark.skipif(shutil.which("blastn") is None, reason="BLAST+ not installed")
def test_end_to_end_on_fixture_and_tuning(tmp_path, monkeypatch):
    monkeypatch.setattr(train_mod, "get_device", lambda: "cpu")
    monkeypatch.setattr("src.models.classify.get_device", lambda: "cpu")
    ref = tmp_path / "reference"
    shutil.copytree(FIX / "reference", ref)
    train_mod.train(ref, seed=0, epochs=1)
    pred = classify(FIX / "mock" / "asv.fasta", ref, tmp_path / "o", tau=0.3, id_min=0.98)
    p = pd.read_csv(pred, sep="\t", keep_default_na=False)
    assert list(p.columns) == ["asv_id", "method", "predicted_taxon", "rank", "confidence", "status", "cluster_id"]
    assert set(p["method"]) == {"cnn_verified"} and set(p["rank"]) <= {"species", "genus", "family", "unresolved"}
    best, table = tune_identity(FIX / "mock" / "asv.fasta", FIX / "mock" / "truth.tsv", ref, tau=0.3)
    assert best in (0.93, 0.94, 0.95, 0.96, 0.97, 0.975, 0.98, 0.985, 0.99) and len(table) == 9
    assert json.loads((ref / "model" / "config.json").read_text())["verify_identity"] == best


def test_pipeline_accepts_cnn_verified():
    from src.pipeline.run import ALLOWED_METHODS
    assert "cnn_verified" in ALLOWED_METHODS
