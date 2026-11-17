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


def test_augment_max_sub_rate_is_a_parameter():
    from src.models.augment import MAX_SUB_RATE
    assert MAX_SUB_RATE == 0.03
    seq = "A" * 180  # any non-A is a substitution or an inserted base (an indel adds at most 2)
    off = [sum(c != "A" for c in augment(seq, np.random.default_rng(s), max_sub_rate=0.0)) for s in range(200)]
    on = [sum(c != "A" for c in augment(seq, np.random.default_rng(s))) for s in range(200)]
    assert max(off) <= 2 and np.mean(on) > 2  # default 0.03: mean about 0.015 * 175 * 0.75 ~ 2 plus indels


def test_assign_rank_rank_specific_thresholds():
    sp, genus_of, family_of = ["a", "b", "c", "d"], np.array([0, 0, 1, 2]), np.array([0, 0, 0, 1])
    g, f = ["G0", "G1", "G2"], ["F0", "F1"]
    p = np.array([0.45, 0.45, 0.05, 0.05])  # genus G0 0.9, family F0 0.95
    call = lambda **kw: assign_rank(p, sp, genus_of, g, family_of, f, 0.7, **kw)[:2]  # noqa: E731
    assert call() == ("G0", "genus")  # defaults: tau for every rank
    assert call(tau_genus=0.95) == ("F0", "family")
    assert call(tau_genus=0.95, tau_family=0.99) == ("", "unresolved")
    assert call(tau_genus=0.3) == ("G0", "genus")


def test_choose_rank_taus_toy():
    from src.models.calibrate import choose_rank_taus
    genus_of, family_of = np.array([0, 0, 1, 2]), np.array([0, 0, 0, 1])
    probs = np.array([[.45, .45, .05, .05],   # genus G0 0.9 (true G0, F0)
                      [.1, .1, .2, .6]])      # species 0.6 < 0.7, genus G2 0.6 (true G2, F1)
    tg, tf, sw = choose_rank_taus(probs, np.array([0, 2]), np.array([0, 1]), genus_of, family_of, tau=0.7)
    row = {r["tau"]: r for r in sw["tau_genus_sweep"]}
    assert (row[0.6]["correct"], row[0.6]["wrong"], row[0.6]["score"]) == (2, 0, 1.0)
    assert (row[0.65]["correct"], row[0.65]["wrong"], row[0.65]["score"]) == (1, 0, 0.5)
    assert (row[0.95]["correct"], row[0.95]["wrong"], row[0.95]["score"]) == (0, 0, 0.0)
    assert tg == 0.1 and tf == 0.1  # every call is right: ties go to the lowest threshold
    # with a lower species tau the second sequence becomes a species call: its genus is right at any tau_genus
    _, _, sw2 = choose_rank_taus(probs, np.array([0, 2]), np.array([0, 1]), genus_of, family_of, tau=0.5)
    assert {r["tau"]: r["correct"] for r in sw2["tau_genus_sweep"]}[0.95] == 1


def test_choose_rank_taus_low_thresholds_with_mostly_wrong_calls_are_not_chosen():
    from src.models.calibrate import choose_rank_taus
    genus_of, family_of = np.array([0, 1, 2, 3]), np.array([0, 0, 0, 0])  # four genera, one family
    # one sequence right at genus with p 0.9; three at p 0.34 whose top genus is wrong (true genus is another one)
    probs = np.array([[.9, .05, .03, .02]] + [[.34, .33, .33, 0.0]] * 3)
    true_g = np.array([0, 1, 1, 1])
    tg, _, sw = choose_rank_taus(probs, true_g, np.zeros(4, int), genus_of, family_of, tau=0.99)
    row = {r["tau"]: r for r in sw["tau_genus_sweep"]}
    assert (row[0.3]["correct"], row[0.3]["wrong"], row[0.3]["score"]) == (1, 3, -0.5)
    assert (row[0.35]["correct"], row[0.35]["wrong"], row[0.35]["score"]) == (1, 0, 0.25)
    assert tg == 0.35  # not 0.10: the low thresholds add only wrong calls


def test_train_saves_new_config_and_classify_reads_rank_taus(tmp_path, monkeypatch):
    monkeypatch.setattr(train_mod, "get_device", lambda: "cpu")
    monkeypatch.setattr("src.models.classify.get_device", lambda: "cpu")
    ref = tmp_path / "reference"
    shutil.copytree(FIX / "reference", ref)
    cfg_path = train_mod.train(ref, seed=0, epochs=1, max_sub_rate=0.02, aug_calibration=True) / "config.json"
    cfg = json.loads(cfg_path.read_text())
    assert cfg["max_sub_rate"] == 0.02 and cfg["aug_calibration"] is True
    assert 0.1 <= cfg["tau_genus"] <= 0.95 and 0.1 <= cfg["tau_family"] <= 0.95
    assert len(cfg["tau_genus_sweep"]) == len(cfg["tau_family_sweep"]) == 18 and cfg["tau_genus_sweep"][0]["tau"] == 0.1
    assert {"correct", "wrong", "score"} <= set(cfg["tau_genus_sweep"][0])

    def ranks(**over):
        cfg_path.write_text(json.dumps({**cfg, **over}))
        out = classify(FIX / "mock" / "asv.fasta", ref, tmp_path / "o", tau=0.95)
        return set(pd.read_csv(out, sep="\t", keep_default_na=False)["rank"])
    assert not ({"genus", "family"} & ranks(tau_genus=0.999, tau_family=0.999))  # nothing reaches 0.999
    old = {k: v for k, v in cfg.items() if k not in ("tau_genus", "tau_family")}
    cfg_path.write_text(json.dumps(old))  # old model: tau for all ranks, must not crash
    assert classify(FIX / "mock" / "asv.fasta", ref, tmp_path / "o2", tau=0.95).exists()


def test_retune_tau_writes_all_three(tmp_path, monkeypatch):
    from src.models import retune_tau as rt
    monkeypatch.setattr(train_mod, "get_device", lambda: "cpu")
    monkeypatch.setattr(rt, "get_device", lambda: "cpu")
    ref = tmp_path / "reference"
    shutil.copytree(FIX / "reference", ref)
    cfg_path = train_mod.train(ref, seed=0, epochs=1) / "config.json"
    cfg = json.loads(cfg_path.read_text())
    cfg_path.write_text(json.dumps({k: v for k, v in cfg.items() if k not in ("tau_genus", "tau_family")}))
    tau = rt.retune_tau(ref)
    new = json.loads(cfg_path.read_text())
    assert new["tau"] == tau == cfg["tau"] and new["tau_genus"] == cfg["tau_genus"] and new["tau_family"] == cfg["tau_family"]
