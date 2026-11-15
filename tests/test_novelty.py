import numpy as np
import pandas as pd

from src.uncertainty.novelty import cluster_embeddings, cluster_unresolved, evaluate_novelty

COLS = ["asv_id", "method", "predicted_taxon", "rank", "confidence", "status", "cluster_id"]


def test_three_blobs_give_three_clusters():
    rng = np.random.default_rng(0)
    centres = rng.normal(size=(3, 64)) * 10
    emb = np.vstack([c + rng.normal(size=(30, 64)) for c in centres])
    labels, xy = cluster_embeddings(emb, seed=0)
    assert xy.shape == (90, 2)
    assert len(set(labels) - {-1}) == 3
    assert all(len(set(labels[i * 30:(i + 1) * 30] - 0) - {-1}) == 1 for i in range(3))  # one cluster per blob


def test_fewer_than_ten_uncertain_asvs_no_crash(tmp_path):
    rows = [(f"a{i}", "cnn", "", "unresolved", "0.2", "unresolved", "") for i in range(4)]
    rows += [(f"b{i}", "cnn", "X y", "species", "0.9", "assigned", "") for i in range(20)]
    pd.DataFrame(rows, columns=COLS).to_csv(tmp_path / "p.tsv", sep="\t", index=False)
    # reference dir and fasta do not exist: they must not be touched below the threshold
    out = cluster_unresolved(tmp_path / "none.fasta", tmp_path / "p.tsv", tmp_path / "no_ref", tmp_path / "out")
    res = pd.read_csv(out, sep="\t", keep_default_na=False)
    assert len(res) == 24 and (res["cluster_id"] == "").all()
    assert not (tmp_path / "out" / "novelty_umap.tsv").exists()


def test_evaluate_novelty(tmp_path):
    pred = pd.DataFrame([
        ("n1", "cnn", "", "unresolved", "0.9", "unresolved", "0"),   # stored confidence of unresolved is ignored
        ("n2", "cnn", "G", "genus", "0.5", "low_confidence", "0"),
        ("n3", "cnn", "S z", "species", "0.8", "assigned", ""),      # novel but confidently named
        ("k1", "cnn", "A b", "species", "0.99", "assigned", ""),
        ("k2", "cnn", "A c", "species", "0.95", "assigned", ""),
        ("k3", "cnn", "", "unresolved", "0.1", "unresolved", "-1"),
    ], columns=COLS)
    truth = pd.DataFrame({"asv_id": ["n1", "n2", "n3", "k1", "k2", "k3"],
                          "species": ["P q", "P q", "R s", "A b", "A c", "A d"],
                          "in_reference": ["false"] * 3 + ["true"] * 3})
    pred.to_csv(tmp_path / "p.tsv", sep="\t", index=False)
    truth.to_csv(tmp_path / "t.tsv", sep="\t", index=False)
    r = evaluate_novelty(tmp_path / "p.tsv", tmp_path / "t.tsv")
    assert (r["n_novel"], r["n_known"]) == (3, 3)
    assert abs(r["novelty_recall"] - 2 / 3) < 1e-9
    assert r["ari"] == 1.0 and r["n_novel_clustered"] == 2  # n1, n2 share a cluster and a species
    assert 0.5 < r["auroc"] <= 1.0
    assert (tmp_path / "novelty_metrics.json").exists()
    r2 = evaluate_novelty(tmp_path / "p.tsv", tmp_path / "t.tsv", exclude_species={"R s"})
    assert r2["n_novel"] == 2 and r2["novelty_recall"] == 1.0  # excluded species are dropped entirely
