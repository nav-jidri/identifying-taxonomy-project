"""Cluster low-confidence / unresolved ASVs into candidate novel taxa (UMAP + HDBSCAN on CNN embeddings)."""

import argparse
import json
import logging
from pathlib import Path

import numpy as np
import pandas as pd
import torch
from Bio import SeqIO
from sklearn.cluster import HDBSCAN
from sklearn.metrics import adjusted_rand_score, roc_auc_score

from src.models.cnn import CNN
from src.models.encoding import to_index
from src.models.train import to_onehot
from src.utils.device import get_device

log = logging.getLogger(__name__)
MIN_ASVS = 10
UNCERTAIN = {"low_confidence", "unresolved"}


def cluster_embeddings(emb: np.ndarray, seed: int = 0, min_cluster_size: int = 5) -> tuple[np.ndarray, np.ndarray]:
    """UMAP (10-d) then HDBSCAN(min_cluster_size, default 5); also a 2-d UMAP. Returns (labels with -1 = noise, xy)."""
    import umap  # slow import, only needed here

    n = len(emb)
    kw = dict(n_neighbors=min(15, n - 1), min_dist=0.0, random_state=seed, init="random" if n < 30 else "spectral")
    z = umap.UMAP(n_components=10, **kw).fit_transform(emb)
    xy = umap.UMAP(n_components=2, **kw).fit_transform(emb)
    return HDBSCAN(min_cluster_size=min_cluster_size).fit_predict(z), xy


def _embed(reference_dir: Path, seqs: list[str]) -> np.ndarray:
    model_dir = reference_dir / "model"
    labels = json.loads((model_dir / "labels.json").read_text())
    length = json.loads((model_dir / "config.json").read_text())["length"]
    device = get_device()
    model = CNN(len(labels)).to(device)
    model.load_state_dict(torch.load(model_dir / "model.pt", map_location=device))
    model.eval()
    idx = torch.from_numpy(np.stack([to_index(s, length) for s in seqs]))
    with torch.no_grad():
        return torch.cat([model.embed(to_onehot(idx[i:i + 512].to(device))).cpu()
                          for i in range(0, len(idx), 512)]).numpy()


def cluster_unresolved(asv_fasta: Path, predictions: Path, reference_dir: Path, out_dir: Path,
                       min_cluster_size: int = 5) -> Path:
    """Writes out_dir/predictions.tsv with cluster_id filled for CNN rows with status low_confidence or
    unresolved (-1 = HDBSCAN noise; empty = not clustered) and out_dir/novelty_umap.tsv. Fewer than 10 such
    ASVs: no clustering, predictions are copied unchanged. Returns the written predictions path."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    pred = pd.read_csv(predictions, sep="\t", dtype=str, keep_default_na=False)
    out = out_dir / "predictions.tsv"
    sel = pred["status"].isin(UNCERTAIN) & (pred["method"] == "cnn")
    if sel.sum() < MIN_ASVS:
        log.info("only %d uncertain ASVs (< %d): no clustering", int(sel.sum()), MIN_ASVS)
        pred.to_csv(out, sep="\t", index=False)
        return out

    seqs = {r.id: str(r.seq) for r in SeqIO.parse(asv_fasta, "fasta")}
    ids = pred.loc[sel, "asv_id"].tolist()
    labels, xy = cluster_embeddings(_embed(Path(reference_dir), [seqs[i] for i in ids]), min_cluster_size=min_cluster_size)
    pred.loc[sel, "cluster_id"] = labels.astype(str)
    pred.to_csv(out, sep="\t", index=False)
    pd.DataFrame({"asv_id": ids, "x": xy[:, 0], "y": xy[:, 1], "cluster_id": labels}).to_csv(
        out_dir / "novelty_umap.tsv", sep="\t", index=False)
    log.info("%d uncertain ASVs -> %d clusters, %d noise", len(ids), len(set(labels) - {-1}), int((labels == -1).sum()))
    return out


def evaluate_novelty(predictions: Path, truth: Path, probabilities: Path | None = None,
                     exclude_species: set[str] | None = None, out_path: Path | None = None) -> dict:
    """Novelty metrics on ASVs with a truth row (truth in_reference=false = novel, true = known).

    - novelty_recall: fraction of novel ASVs not assigned at species level (status != assigned).
    - auroc: AUROC of the novelty score (novel vs known). With `probabilities` (probabilities.parquet) the
      score is 1 - max species probability; without it, 1 - confidence with confidence of unresolved rows
      taken as 0 (the stored value is not meaningful for evaluation).
    - ari: adjusted Rand index of cluster_id vs true species among clustered (not noise) novel ASVs.
    `exclude_species`: truth species to drop entirely (e.g. held-out species used for tau tuning).
    Writes novelty_metrics.json next to `predictions` unless out_path is given."""
    pred = pd.read_csv(predictions, sep="\t", dtype=str, keep_default_na=False)
    pred = pred[pred["method"] == "cnn"]
    t = pd.read_csv(truth, sep="\t", dtype=str, keep_default_na=False)
    if exclude_species:
        t = t[~t["species"].isin(exclude_species)]
    d = t.merge(pred, on="asv_id")
    d["novel"] = d["in_reference"].str.lower() == "false"
    conf = d["confidence"].astype(float).where(d["status"] != "unresolved", 0.0)
    if probabilities is not None:
        top = pd.read_parquet(probabilities).groupby("asv_id")["prob"].max()
        conf = d["asv_id"].map(top).fillna(0.0)
    d["novelty_score"] = 1.0 - conf

    novel, known = d[d["novel"]], d[~d["novel"]]
    clustered = novel[~novel["cluster_id"].isin(["", "-1"])]
    res = {
        "n_novel": len(novel), "n_known": len(known), "n_novel_species": int(novel["species"].nunique()),
        "novelty_recall": float((novel["status"] != "assigned").mean()) if len(novel) else None,
        "known_flagged_fraction": float((known["status"] != "assigned").mean()) if len(known) else None,
        "auroc": float(roc_auc_score(d["novel"], d["novelty_score"])) if d["novel"].nunique() == 2 else None,
        "n_novel_clustered": len(clustered),
        "ari": float(adjusted_rand_score(clustered["species"], clustered["cluster_id"])) if len(clustered) > 1 else None,
    }
    Path(out_path or Path(predictions).parent / "novelty_metrics.json").write_text(json.dumps(res, indent=1))
    return res


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--asv-fasta", type=Path, required=True)
    p.add_argument("--predictions", type=Path, required=True)
    p.add_argument("--reference-dir", type=Path, required=True)
    p.add_argument("--out-dir", type=Path, required=True)
    p.add_argument("--min-cluster-size", type=int, default=5)
    p.add_argument("--truth", type=Path, help="truth.tsv: also write novelty_metrics.json")
    p.add_argument("--probabilities", type=Path, help="probabilities.parquet for the AUROC score")
    p.add_argument("--exclude-tau-heldout", action="store_true",
                   help="drop truth species used for tau tuning (config.json tau_heldout_species)")
    a = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    out = cluster_unresolved(a.asv_fasta, a.predictions, a.reference_dir, a.out_dir, a.min_cluster_size)
    if a.truth:
        excl = set(json.loads((a.reference_dir / "model" / "config.json").read_text())["tau_heldout_species"]) \
            if a.exclude_tau_heldout else None
        print(json.dumps(evaluate_novelty(out, a.truth, a.probabilities, excl, a.out_dir / "novelty_metrics.json"), indent=1))


if __name__ == "__main__":
    main()
