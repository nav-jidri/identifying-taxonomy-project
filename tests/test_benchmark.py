import json
import shutil
from pathlib import Path

import pandas as pd

from src.models import train as train_mod
from src.uncertainty.benchmark import build_benchmark, cluster_stats, rank_stats, run_benchmark

FIX = Path(__file__).parent / "fixtures"
COLS = ["asv_id", "method", "predicted_taxon", "rank", "confidence", "status", "cluster_id"]


def test_cluster_and_rank_stats_hand_made():
    pred = pd.DataFrame([
        ("n1", "cnn", "G1", "genus", "0.8", "low_confidence", "0"),
        ("n2", "cnn", "G2", "genus", "0.8", "low_confidence", "0"),   # wrong genus
        ("n3", "cnn", "", "unresolved", "0.2", "unresolved", "0"),
        ("n4", "cnn", "", "unresolved", "0.2", "unresolved", "-1"),
        ("k1", "cnn", "K a", "species", "0.9", "assigned", ""),
        ("k2", "cnn", "", "unresolved", "0.1", "unresolved", "1"),
        ("k3", "cnn", "F9", "family", "0.7", "low_confidence", "1"),
        ("n5", "cnn", "S1 x", "species", "0.9", "assigned", ""),
    ], columns=COLS)
    truth = pd.DataFrame({"asv_id": ["n1", "n2", "n3", "n4", "k1", "k2", "k3", "n5"],
                          "species": ["G1 a", "G1 b", "G1 c", "G3 a", "K a", "K b", "K c", "S1 y"],
                          "genus": ["G1", "G1", "G1", "G3", "K", "K", "K", "S1"],
                          "family": ["F1"] * 4 + ["F2"] * 3 + ["F3"],
                          "in_reference": ["false"] * 4 + ["true"] * 3 + ["false"]})
    tax = pd.DataFrame({"species": ["S1 x"], "genus": ["S1"]})
    c = cluster_stats(pred, truth)
    assert (c["n_uncertain"], c["n_uncertain_novel"], c["n_clusters"]) == (6, 4, 2)
    assert c["noise_share"] == 1 / 6 and c["n_clusters_majority_novel"] == 1  # cluster 0 is all novel, 1 has none
    assert c["n_novel_clustered"] == 3 and c["ari_genus"] is not None
    r = rank_stats(pred, truth, tax)
    assert r["genus_calls_correct_genus"] == 0.5 and r["n_genus_calls"] == 2
    assert r["novel_share_by_rank"]["unresolved"] == 0.4  # n3, n4 of 5 novel
    assert r["species_calls_in_correct_genus"] == 1.0  # n5 named S1 x, true genus S1


def test_benchmark_end_to_end_on_fixture(tmp_path, monkeypatch):
    monkeypatch.setattr(train_mod, "get_device", lambda: "cpu")
    monkeypatch.setattr("src.models.classify.get_device", lambda: "cpu")
    monkeypatch.setattr("src.uncertainty.novelty.get_device", lambda: "cpu")
    ref = tmp_path / "reference"
    shutil.copytree(FIX / "reference", ref)
    train_mod.train(ref, seed=0, epochs=2)
    tuned = set(json.loads((ref / "model" / "config.json").read_text())["tau_heldout_species"])

    fasta, truth = build_benchmark(ref, tmp_path / "b")
    t = pd.read_csv(truth, sep="\t")
    assert list(t.columns) == ["asv_id", "species", "genus", "family", "in_reference"]
    novel = t[t["in_reference"] == False]  # noqa: E712  (pandas parses true/false as bool)
    assert len(novel) > 0 and not (set(novel["species"]) & tuned)  # tuning half never used for novelty metrics
    assert (t["in_reference"] == True).sum() == len(novel)  # noqa: E712  equal-sized known sample

    res = run_benchmark(ref, tmp_path / "b", min_cluster_sizes=(5,))
    assert res["n_novel"] == len(novel) and "min_cluster_size_5" in res
    assert (tmp_path / "b" / "novelty_metrics.json").exists()
