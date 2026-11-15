"""Temperature scaling, expected calibration error and tau selection."""

import numpy as np
import torch
from torch.nn import functional as F

TAUS = np.round(np.arange(0.30, 0.951, 0.05), 2)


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


def calibrate(val_logits: torch.Tensor, val_labels: torch.Tensor, held_logits: torch.Tensor | None = None,
              test_logits: torch.Tensor | None = None, test_labels: torch.Tensor | None = None) -> dict:
    """Fit T on validation logits, report ECE/NLL before and after, choose tau. Returns a flat dict."""
    t = fit_temperature(val_logits, val_labels)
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
