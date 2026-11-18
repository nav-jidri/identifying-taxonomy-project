"""Temperature scaling, expected calibration error and tau selection."""

import numpy as np
import pandas as pd
import torch
from torch.nn import functional as F

TAUS = np.round(np.arange(0.30, 0.951, 0.05), 2)  # species tau sweep
RANK_TAUS = np.round(np.arange(0.10, 0.951, 0.05), 2)  # tau_genus / tau_family sweep


def fit_temperature(logits: torch.Tensor, labels: torch.Tensor) -> float:
    """Optimise log T with LBFGS on the NLL of softmax(logits / T)."""
    logits, labels = logits.double(), labels.long()
    log_t = torch.zeros(1, dtype=torch.float64, requires_grad=True)
    opt = torch.optim.LBFGS([log_t], lr=0.1, max_iter=200, line_search_fn="strong_wolfe")

    def closure() -> torch.Tensor:
        opt.zero_grad()
        loss = F.cross_entropy(logits / log_t.exp(), labels)
        loss.backward()
        return loss

    opt.step(closure)
    return float(log_t.detach().exp())


def ece(confidences: np.ndarray, correct: np.ndarray, n_bins: int = 15) -> float:
    """Expected calibration error with equal-width bins on [0, 1]."""
    conf, correct = np.asarray(confidences, float), np.asarray(correct, float)
    bins = np.minimum((conf * n_bins).astype(int), n_bins - 1)
    total = 0.0
    for b in range(n_bins):
        m = bins == b
        if m.any():
            total += m.mean() * abs(correct[m].mean() - conf[m].mean())
    return float(total)


def nll(logits: torch.Tensor, labels: torch.Tensor, temperature: float = 1.0) -> float:
    return float(F.cross_entropy(logits.double() / temperature, labels.long()))


def _conf_correct(logits: torch.Tensor, labels: torch.Tensor, temperature: float) -> tuple[np.ndarray, np.ndarray]:
    conf, pred = torch.softmax(logits.double() / temperature, dim=1).max(dim=1)
    return conf.numpy(), (pred == labels.long()).numpy()


def choose_tau(val_conf: np.ndarray, val_correct: np.ndarray, held_conf: np.ndarray,
               taus: np.ndarray = TAUS) -> tuple[float, list[dict]]:
    """Pick tau maximising the balanced score 0.5 * (known_correct + heldout_rejected), where
    known_correct = share of known (val) sequences correctly called at species level and
    heldout_rejected = share of held-out sequences NOT called at species level (held-out species are never
    classes, so any species call on them is wrong). Ties go to the lowest tau. Returns (tau, sweep table)."""
    sweep = []
    for tau in taus:
        assigned = val_conf >= tau
        known_correct = float((assigned & val_correct).mean())
        wrong = float((held_conf >= tau).mean()) if len(held_conf) else 0.0
        sweep.append({"tau": float(tau), "known_coverage": float(assigned.mean()),
                      "known_assigned_accuracy": float(val_correct[assigned].mean()) if assigned.any() else 0.0,
                      "known_correct": known_correct, "heldout_wrongly_assigned": wrong,
                      "heldout_rejected": 1.0 - wrong, "score": 0.5 * (known_correct + 1.0 - wrong)})
    best = max(sweep, key=lambda r: (round(r["score"], 12), -r["tau"]))
    return best["tau"], sweep


def _agg(p: np.ndarray, index_of: np.ndarray, n: int) -> np.ndarray:
    """Sum species probabilities (rows of p) into n groups given the group index of every species."""
    m = np.zeros((p.shape[1], n), dtype=np.float32)
    m[np.arange(p.shape[1]), index_of] = 1.0
    return p.astype(np.float32) @ m


def _sweep_row(tau: float, called: np.ndarray, truth: np.ndarray) -> dict:
    ok = int(((called >= 0) & (called == truth)).sum())
    wrong = int(((called >= 0) & (called != truth)).sum())
    return {"tau": float(tau), "coverage": float((called >= 0).mean()), "correct": ok, "wrong": wrong,
            "accuracy": float((called == truth).mean()), "score": (ok - wrong) / len(called)}


def choose_rank_taus(probs: np.ndarray, true_genus: np.ndarray, true_family: np.ndarray, genus_of: np.ndarray,
                     family_of: np.ndarray, tau: float, taus: np.ndarray = RANK_TAUS) -> tuple[float, float, dict]:
    """Pick tau_genus then tau_family (sweep 0.10..0.95) on pooled tuning sequences (val + held-out tuning half).

    probs: (n, species) calibrated probabilities; true_genus / true_family: index into the genus / family
    numbering of genus_of / family_of (-1 = not in the reference). Fallback order as in classify: species if
    max p >= tau (its genus and family count), else genus if its probability >= tau_genus, else family if
    >= tau_family. Objective at that rank = (correct calls - wrong calls) / n, no call scores 0; ties go to the
    lowest threshold. tau_genus is chosen first (the family call then uses it). Returns both thresholds and a
    sweep table per rank (tau, coverage, correct, wrong, accuracy, score).
    """
    n_g, n_f = int(genus_of.max()) + 1, int(family_of.max()) + 1
    sp_i, sp_p = probs.argmax(1), probs.max(1)
    sp_ok = sp_p >= tau
    g = _agg(probs, genus_of, n_g)
    f = _agg(probs, family_of, n_f)
    g_i, g_p, f_i, f_p = g.argmax(1), g.max(1), f.argmax(1), f.max(1)
    fam_of_genus = np.zeros(n_g, dtype=int)
    fam_of_genus[genus_of] = family_of

    def genus_call(tg: float) -> np.ndarray:
        return np.where(sp_ok, genus_of[sp_i], np.where(g_p >= tg, g_i, -1))

    best = lambda sweep: max(sweep, key=lambda r: (round(r["score"], 12), -r["tau"]))["tau"]  # noqa: E731
    gen_sweep = [_sweep_row(tg, genus_call(tg), true_genus) for tg in taus]
    best_g = best(gen_sweep)
    gc = genus_call(best_g)
    fam_sweep = [_sweep_row(tf, np.where(gc >= 0, fam_of_genus[np.maximum(gc, 0)], np.where(f_p >= tf, f_i, -1)),
                            true_family) for tf in taus]
    return best_g, best(fam_sweep), {"tau_genus_sweep": gen_sweep, "tau_family_sweep": fam_sweep}


def tune_rank_taus(val_logits: torch.Tensor, val_species: list[str], held_logits: torch.Tensor | None,
                   held_species: list[str], temperature: float, species: list[str], tax: pd.DataFrame,
                   tau: float) -> tuple[float, float, dict]:
    """choose_rank_taus on val + held-out tuning sequences. tax: reference taxonomy (species, genus, family)."""
    t = tax.drop_duplicates("species").set_index("species")
    cls = t.loc[species]
    genera, genus_of = np.unique(cls["genus"].to_numpy(), return_inverse=True)
    families, family_of = np.unique(cls["family"].to_numpy(), return_inverse=True)
    names = list(val_species) + list(held_species)
    logits = val_logits if held_logits is None or not len(held_logits) else torch.cat([val_logits, held_logits])
    probs = torch.softmax(logits.double() / temperature, dim=1).numpy()
    gi, fi = {g: i for i, g in enumerate(genera)}, {f: i for i, f in enumerate(families)}
    tg = np.array([gi.get(t.loc[s, "genus"], -1) for s in names])
    tf = np.array([fi.get(t.loc[s, "family"], -1) for s in names])
    return choose_rank_taus(probs, tg, tf, genus_of, family_of, tau)


def calibrate(val_logits: torch.Tensor, val_labels: torch.Tensor, held_logits: torch.Tensor | None = None,
              test_logits: torch.Tensor | None = None, test_labels: torch.Tensor | None = None,
              fit_logits: torch.Tensor | None = None, fit_labels: torch.Tensor | None = None) -> dict:
    """Fit T on validation logits (or on fit_logits/fit_labels, e.g. augmented val copies, if given), report
    ECE/NLL before and after on the clean validation logits, choose tau. Returns a flat dict."""
    t = fit_temperature(val_logits if fit_logits is None else fit_logits, val_labels if fit_labels is None else fit_labels)
    out = {"T": t}
    for name, (lg, lb) in {"": (val_logits, val_labels), "test_": (test_logits, test_labels)}.items():
        if lg is None:
            continue
        for tag, temp in (("before", 1.0), ("after", t)):
            conf, ok = _conf_correct(lg, lb, temp)
            out[f"{name}ece_{tag}"] = ece(conf, ok)
            out[f"{name}nll_{tag}"] = nll(lg, lb, temp)
    vconf, vok = _conf_correct(val_logits, val_labels, t)
    hconf = np.array([]) if held_logits is None or len(held_logits) == 0 else \
        torch.softmax(held_logits.double() / t, dim=1).max(dim=1).values.numpy()
    out["tau"], out["tau_sweep"] = choose_tau(vconf, vok, hconf)
    return out
