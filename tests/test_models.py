import json
import shutil
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import torch

from src.models import train as train_mod
from src.models.augment import augment
from src.models.classify import assign_rank, classify
from src.models.cnn import CNN
from src.models.encoding import one_hot

FIX = Path(__file__).parent / "fixtures"


def test_one_hot_shape_padding_and_n():
    x = one_hot("ACGTN", length=8)
    assert x.shape == (4, 8) and x.dtype == np.float32
    assert x[:, :4].tolist() == np.eye(4).tolist()  # A,C,G,T channels
    assert x[:, 4:].sum() == 0  # N and right padding are all zeros
    assert one_hot("acgt", 4).sum() == 4  # lower case accepted


def test_one_hot_centre_crop():
    seq = "T" * 5 + "A" * 10 + "C" * 5  # length 20 -> centre 10
    assert one_hot(seq, 10).argmax(0).tolist() == [0] * 10


def test_augment_seeded_and_bounded():
    seq = "ACGT" * 45  # 180 bp
    a = [augment(seq, np.random.default_rng(1)) for _ in range(2)]
    assert a[0] == a[1]
    lens = [len(augment(seq, np.random.default_rng(s))) for s in range(300)]
    assert min(lens) >= 180 - 16 - 2 and max(lens) <= 180 + 2
    assert len(set(lens)) > 1


def test_cnn_shapes():
    m = CNN(7).eval()
    x = torch.zeros(3, 4, 220)
    assert m(x).shape == (3, 7) and m.embed(x).shape == (3, 256)


def test_assign_rank_fallback():
    species = ["A a", "A b", "B c", "C d"]
    genus_of, genera = np.array([0, 0, 1, 2]), ["A", "B", "C"]
    family_of, families = np.array([0, 0, 0, 1]), ["F1", "F2"]
    args = (species, genus_of, genera, family_of, families)
    assert assign_rank(np.array([0.8, 0.1, 0.05, 0.05]), *args, 0.7) == ("A a", "species", pytest.approx(0.8), "assigned")
    assert assign_rank(np.array([0.4, 0.4, 0.1, 0.1]), *args, 0.7) == ("A", "genus", pytest.approx(0.8), "low_confidence")
    assert assign_rank(np.array([0.3, 0.2, 0.3, 0.2]), *args, 0.7) == ("F1", "family", pytest.approx(0.8), "low_confidence")
    taxon, rank, _, status = assign_rank(np.array([0.25, 0.25, 0.25, 0.25]), *args, 0.9)
    assert (taxon, rank, status) == ("", "unresolved", "unresolved")


def test_train_and_classify_on_fixture(tmp_path, monkeypatch):
    monkeypatch.setattr(train_mod, "get_device", lambda: "cpu")
    monkeypatch.setattr("src.models.classify.get_device", lambda: "cpu")
    ref = tmp_path / "reference"
    shutil.copytree(FIX / "reference", ref)
    model_dir = train_mod.train(ref, seed=0, epochs=2)
    for f in ("model.pt", "labels.json", "config.json", "temperature.json"):
        assert (model_dir / f).exists()
    split = pd.read_csv(ref / "split.tsv", sep="\t").merge(pd.read_csv(ref / "reference_taxonomy.tsv", sep="\t"))
    assert len(json.loads((model_dir / "labels.json").read_text())) == split.loc[split.split == "train", "species"].nunique()
    temp = json.loads((model_dir / "temperature.json").read_text())
    assert temp["T"] > 0 and {"ece_before", "ece_after", "nll_before", "nll_after"} <= set(temp)
    assert 0.3 <= json.loads((model_dir / "config.json").read_text())["tau"] <= 0.95

    pred = classify(FIX / "mock" / "asv.fasta", ref, tmp_path / "out", tau=0.7)
    p = pd.read_csv(pred, sep="\t", keep_default_na=False)
    assert list(p.columns) == ["asv_id", "method", "predicted_taxon", "rank", "confidence", "status", "cluster_id"]
    n_asv = (FIX / "mock" / "asv.fasta").read_text().count(">")
    assert len(p) == n_asv and set(p["method"]) == {"cnn"}
    assert set(p["rank"]) <= {"species", "genus", "family", "unresolved"}
    assert set(p["status"]) <= {"assigned", "low_confidence", "unresolved"}
    assert p["confidence"].between(0, 1).all() and (p["cluster_id"] == "").all()
    probs = pd.read_parquet(tmp_path / "out" / "probabilities.parquet")
    assert list(probs.columns) == ["asv_id", "taxon", "prob"] and (probs["prob"] >= 1e-4).all()
