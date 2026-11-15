import numpy as np
import torch

from src.models.calibrate import calibrate, choose_tau, ece, fit_temperature


def _synthetic(n=20000, k=6, scale=1.0, seed=0):
    """Labels sampled from softmax(z); returns scale * z as the model's logits."""
    g = torch.Generator().manual_seed(seed)
    z = torch.randn(n, k, generator=g) * 1.5
    labels = torch.multinomial(torch.softmax(z, 1), 1, generator=g).squeeze(1)
    return z * scale, labels


def test_fit_temperature_recovers_two():
    logits, labels = _synthetic(scale=2.0)
    assert abs(fit_temperature(logits, labels) - 2.0) < 0.15


def test_fit_temperature_already_calibrated_is_one():
    logits, labels = _synthetic(scale=1.0)
    assert abs(fit_temperature(logits, labels) - 1.0) < 0.1


def test_ece_calibrated_is_small_and_overconfident_is_large():
    rng = np.random.default_rng(0)
    conf = rng.uniform(0.3, 1.0, 50000)
    assert ece(conf, rng.random(50000) < conf) < 0.01
    assert ece(np.full(1000, 0.99), rng.random(1000) < 0.6) > 0.3
    assert ece(np.array([1.0]), np.array([True])) == 0.0  # conf == 1.0 falls in the last bin


def test_calibrate_reduces_ece_and_nll():
    logits, labels = _synthetic(scale=2.5)
    out = calibrate(logits[:10000], labels[:10000], test_logits=logits[10000:], test_labels=labels[10000:])
    assert out["ece_after"] < out["ece_before"] and out["nll_after"] < out["nll_before"]
    assert out["test_ece_after"] < out["test_ece_before"]
    assert 0.3 <= out["tau"] <= 0.95 and abs(out["T"] - 2.5) < 0.25


def test_choose_tau_balanced_score():
    val_conf = np.array([0.95, 0.9, 0.8, 0.6, 0.5, 0.4])
    val_ok = np.array([1, 1, 1, 0, 0, 0], bool)  # right above 0.7, wrong below
    held_conf = np.array([0.55, 0.5, 0.45, 0.96])  # held-out species: any species call is wrong
    tau, sweep = choose_tau(val_conf, val_ok, held_conf)
    by_tau = {r["tau"]: r for r in sweep}
    assert tau == 0.6  # score 0.625 from tau 0.6 up to 0.8 (3/6 known correct, 3/4 held-out refused)
    assert by_tau[0.6]["known_correct"] == 0.5 and by_tau[0.6]["heldout_rejected"] == 0.75
    assert by_tau[0.95]["score"] < by_tau[0.6]["score"]  # stricter is NOT automatically better
    assert by_tau[0.3]["score"] == 0.25  # everything called: all held-out wrongly named
    assert choose_tau(val_conf, val_ok, np.array([]))[0] == 0.3  # no held-out data: nothing to refuse
