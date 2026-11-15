"""Novelty benchmark on the reference itself: untouched held-out species (novel) vs test sequences (known).

Novel = split==heldout sequences of species NOT in config.json tau_heldout_species (never used for tau).
Known = an equal-sized seeded random sample of split==test sequences. Every novel species has several
sequences in the reference, so clustering can actually be tested (unlike the mock, one ASV per species).
"""

import argparse
import json
import logging
import shutil
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import adjusted_rand_score

from src.models.classify import classify
from src.models.train import load_reference
from src.uncertainty.novelty import UNCERTAIN, cluster_unresolved, evaluate_novelty

log = logging.getLogger(__name__)


def build_benchmark(reference_dir: Path, out_dir: Path, seed: int = 0) -> tuple[Path, Path]:
    """Writes out_dir/asv.fasta and out_dir/truth.tsv (asv_id = reference accession)."""
    reference_dir, out_dir = Path(reference_dir), Path(out_dir)
    cfg = json.loads((reference_dir / "model" / "config.json").read_text())
    df = load_reference(reference_dir)
    novel = df[(df["split"] == "heldout") & ~df["species"].isin(cfg["tau_heldout_species"])]
    test = df[df["split"] == "test"]
    known = test.sample(n=min(len(novel), len(test)), random_state=seed)
    both = pd.concat([known.assign(in_reference="true"), novel.assign(in_reference="false")])
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "asv.fasta").write_text("".join(f">{a}\n{s}\n" for a, s in zip(both["accession"], both["seq"])))
    truth = both.rename(columns={"accession": "asv_id"})[["asv_id", "species", "genus", "family", "in_reference"]]
    truth.to_csv(out_dir / "truth.tsv", sep="\t", index=False)
    return out_dir / "asv.fasta", out_dir / "truth.tsv"


def cluster_stats(pred: pd.DataFrame, truth: pd.DataFrame) -> dict:
    """Cluster metrics over uncertain ASVs: count, noise share, purity (share of novel members per cluster),
    ARI vs true species and vs true genus among clustered novel ASVs."""
    d = truth.merge(pred[pred["method"] == "cnn"], on="asv_id")
    d["novel"] = d["in_reference"].str.lower() == "false"
    u = d[d["cluster_id"] != ""]
    clustered = u[u["cluster_id"] != "-1"]
    purity = clustered.groupby("cluster_id")["novel"].mean()
    cn = clustered[clustered["novel"]]
    ari = lambda col: float(adjusted_rand_score(cn[col], cn["cluster_id"])) if len(cn) > 1 else None  # noqa: E731
    return {
        "n_uncertain": len(u), "n_uncertain_novel": int(u["novel"].sum()), "n_clusters": len(purity),
        "noise_share": float((u["cluster_id"] == "-1").mean()) if len(u) else None,
        "purity_median": float(purity.median()) if len(purity) else None,
        "n_clusters_majority_novel": int((purity > 0.5).sum()),
        "base_rate_novel_among_uncertain": float(u["novel"].mean()) if len(u) else None,
        "n_novel_clustered": len(cn), "ari_species": ari("species"), "ari_genus": ari("genus"),
    }


def rank_stats(pred: pd.DataFrame, truth: pd.DataFrame, tax: pd.DataFrame) -> dict:
    """How novel sequences are called: share by rank, genus/family accuracy of genus/family calls."""
    d = truth.merge(pred[pred["method"] == "cnn"], on="asv_id")
    nov = d[d["in_reference"].str.lower() == "false"]
    sp_genus = tax.drop_duplicates("species").set_index("species")["genus"]
    sp = nov[nov["rank"] == "species"]
    g, f = nov[nov["rank"] == "genus"], nov[nov["rank"] == "family"]
    return {
        "novel_share_by_rank": {r: float((nov["rank"] == r).mean()) for r in ("species", "genus", "family", "unresolved")},
        "genus_calls_correct_genus": float((g["predicted_taxon"] == g["genus"]).mean()) if len(g) else None,
        "n_genus_calls": len(g),
        "family_calls_correct_family": float((f["predicted_taxon"] == f["family"]).mean()) if len(f) else None,
        "n_family_calls": len(f),
        "species_calls_in_correct_genus": float((sp["predicted_taxon"].map(sp_genus) == sp["genus"]).mean()) if len(sp) else None,
        "n_species_calls": len(sp),
    }


def run_benchmark(reference_dir: Path, out_dir: Path, seed: int = 0, min_cluster_sizes: tuple[int, ...] = (5, 3)) -> dict:
    reference_dir, out_dir = Path(reference_dir), Path(out_dir)
    cfg = json.loads((reference_dir / "model" / "config.json").read_text())
    fasta, truth_path = build_benchmark(reference_dir, out_dir, seed)
    truth = pd.read_csv(truth_path, sep="\t", dtype=str)
    tax = pd.read_csv(reference_dir / "reference_taxonomy.tsv", sep="\t", dtype=str)
    pred_path = classify(fasta, reference_dir, out_dir, tau=cfg["tau"])
    probs = out_dir / "probabilities.parquet"
    pred0 = pd.read_csv(pred_path, sep="\t", dtype=str, keep_default_na=False)
    res: dict = {"tau": cfg["tau"], "seed": seed, "n_novel": int((truth["in_reference"] == "false").sum()),
                 "n_novel_species": int(truth.loc[truth["in_reference"] == "false", "species"].nunique()),
                 "n_known": int((truth["in_reference"] == "true").sum()),
                 "n_uncertain": int(pred0["status"].isin(UNCERTAIN).sum())}
    res.update(rank_stats(pred0, truth, tax))
    for m in min_cluster_sizes:
        sub = out_dir / f"mcs{m}"
        out = cluster_unresolved(fasta, pred_path, reference_dir, sub, min_cluster_size=m)
        nov = evaluate_novelty(out, truth_path, probs, out_path=sub / "novelty_metrics.json")
        res[f"min_cluster_size_{m}"] = {**nov, **cluster_stats(pd.read_csv(out, sep="\t", dtype=str, keep_default_na=False), truth)}
    first = out_dir / f"mcs{min_cluster_sizes[0]}" / "novelty_umap.tsv"
    if first.exists():
        shutil.copy(first, out_dir / "novelty_umap.tsv")
    (out_dir / "novelty_metrics.json").write_text(json.dumps(res, indent=1))
    return res


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--reference-dir", type=Path, required=True)
    p.add_argument("--out-dir", type=Path, required=True)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--min-cluster-sizes", type=int, nargs="+", default=[5, 3])
    a = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    print(json.dumps(run_benchmark(a.reference_dir, a.out_dir, a.seed, tuple(a.min_cluster_sizes)), indent=1))


if __name__ == "__main__":
    main()
