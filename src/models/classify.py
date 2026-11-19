"""Classify ASVs with the trained CNN: species probabilities, rank fallback, predictions.tsv."""

import argparse
import json
import logging
from pathlib import Path

import numpy as np
import pandas as pd
import torch
from Bio import SeqIO

from src.models.cnn import CNN
from src.models.encoding import to_index
from src.models.train import to_onehot
from src.utils.device import get_device

log = logging.getLogger(__name__)
MIN_PROB = 1e-4


def assign_rank(p: np.ndarray, species: list[str], genus_of: np.ndarray, genera: list[str],
                family_of: np.ndarray, families: list[str], tau: float, tau_genus: float | None = None,
                tau_family: float | None = None) -> tuple[str, str, float, str]:
    """(predicted_taxon, rank, confidence, status). Species if p>=tau, else sum to genus (>= tau_genus), then
    family (>= tau_family). tau_genus / tau_family default to tau.

    For `unresolved` the confidence is the best family probability (the last rank tried).
    """
    tau_genus = tau if tau_genus is None else tau_genus
    tau_family = tau if tau_family is None else tau_family
    i = int(p.argmax())
    if p[i] >= tau:
        return species[i], "species", float(p[i]), "assigned"
    g = np.bincount(genus_of, weights=p, minlength=len(genera))
    if g.max() >= tau_genus:
        return genera[int(g.argmax())], "genus", float(min(g.max(), 1.0)), "low_confidence"
    f = np.bincount(family_of, weights=p, minlength=len(families))
    if f.max() >= tau_family:
        return families[int(f.argmax())], "family", float(min(f.max(), 1.0)), "low_confidence"
    return "", "unresolved", float(f.max()), "unresolved"


def cnn_probabilities(asv_fasta: Path, reference_dir: Path) -> tuple:
    """Calibrated species probabilities of every ASV.

    Returns (ids, probs (n_asv, n_species), species, genus_of, genera, family_of, families, config)."""
    reference_dir = Path(reference_dir)
    model_dir = reference_dir / "model"
    labels = json.loads((model_dir / "labels.json").read_text())
    species = [labels[str(i)] for i in range(len(labels))]
    cfg = json.loads((model_dir / "config.json").read_text())
    temp = json.loads((model_dir / "temperature.json").read_text())["T"]

    tax = pd.read_csv(reference_dir / "reference_taxonomy.tsv", sep="\t", dtype=str).drop_duplicates("species")
    tax = tax.set_index("species").loc[species]
    genera, genus_of = np.unique(tax["genus"].to_numpy(), return_inverse=True)
    families, family_of = np.unique(tax["family"].to_numpy(), return_inverse=True)

    device = get_device()
    model = CNN(len(species)).to(device)
    model.load_state_dict(torch.load(model_dir / "model.pt", map_location=device))
    model.eval()

    records = list(SeqIO.parse(asv_fasta, "fasta"))
    probs = np.zeros((len(records), len(species)), dtype=np.float32)
    if records:
        idx = torch.from_numpy(np.stack([to_index(str(r.seq), cfg["length"]) for r in records]))
        with torch.no_grad():
            for start in range(0, len(records), 512):
                logits = model(to_onehot(idx[start:start + 512].to(device))) / temp
                probs[start:start + 512] = torch.softmax(logits, dim=1).cpu().numpy()
    return [r.id for r in records], probs, species, genus_of, list(genera), family_of, list(families), cfg


def classify(asv_fasta: Path, reference_dir: Path, out_dir: Path, tau: float = 0.7) -> Path:
    """Writes out_dir/predictions.tsv and out_dir/probabilities.parquet. Returns the predictions path.

    tau is the species threshold; tau_genus / tau_family are read from model/config.json (default: tau)."""
    out_dir = Path(out_dir)
    ids, probs, species, genus_of, genera, family_of, families, cfg = cnn_probabilities(asv_fasta, reference_dir)
    tau_genus, tau_family = cfg.get("tau_genus", tau), cfg.get("tau_family", tau)  # old models: tau for all ranks
    rows, prob_rows = [], []
    for asv_id, p in zip(ids, probs):
        taxon, rank, conf, status = assign_rank(p, species, genus_of, genera, family_of, families, tau,
                                                tau_genus, tau_family)
        rows.append((asv_id, "cnn", taxon, rank, conf, status, ""))
        for j in np.nonzero(p >= MIN_PROB)[0]:
            prob_rows.append((asv_id, species[j], float(p[j])))

    out_dir.mkdir(parents=True, exist_ok=True)
    pred = out_dir / "predictions.tsv"
    pd.DataFrame(rows, columns=["asv_id", "method", "predicted_taxon", "rank", "confidence", "status",
                                "cluster_id"]).to_csv(pred, sep="\t", index=False)
    pd.DataFrame(prob_rows, columns=["asv_id", "taxon", "prob"]).to_parquet(out_dir / "probabilities.parquet", index=False)
    log.info("classified %d ASVs", len(ids))
    return pred


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--asv-fasta", type=Path, required=True)
    p.add_argument("--reference-dir", type=Path, required=True)
    p.add_argument("--out-dir", type=Path, required=True)
    p.add_argument("--tau", type=float, default=0.7)
    a = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    classify(a.asv_fasta, a.reference_dir, a.out_dir, a.tau)


if __name__ == "__main__":
    main()
