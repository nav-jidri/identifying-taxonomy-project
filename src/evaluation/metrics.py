"""Evaluation of taxonomic predictions against truth: accuracy, macro P/R/F1 and ECE per rank and subset.

Contract (AI_CONTEXT.md): evaluate(predictions, truth, reference_taxonomy, out_path) -> metrics.tsv with columns
method, rank, subset, n, accuracy, precision, recall, f1, ece.
"""

import argparse
import logging
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import precision_recall_fscore_support

from src.models.calibrate import ece as expected_calibration_error

log = logging.getLogger(__name__)
RANKS = ["species", "genus", "family"]
NONE = "__none__"  # "no call at this rank"; never part of the macro-average labels
COLUMNS = ["method", "rank", "subset", "n", "accuracy", "precision", "recall", "f1", "ece"]


def predicted_lineage(pred: pd.DataFrame, tax: pd.DataFrame) -> pd.DataFrame:
    """Columns species, genus, family (empty = no call) from predicted_taxon + rank via the reference taxonomy.

    A species call fills all three ranks, a genus call genus + family, a family call family only."""
    sp = tax.drop_duplicates("species").set_index("species")[["genus", "family"]]
    gen = tax.groupby("genus")["family"].agg(lambda x: x.mode().iat[0])  # genus -> most common family
    taxon, rank = pred["predicted_taxon"].fillna(""), pred["rank"]
    out = pd.DataFrame("", index=pred.index, columns=RANKS)
    s = (rank == "species") & (taxon != "")
    out.loc[s, "species"] = taxon[s]
    out.loc[s, "genus"] = taxon[s].map(sp["genus"]).fillna("")
    out.loc[s, "family"] = taxon[s].map(sp["family"]).fillna("")
    g = (rank == "genus") & (taxon != "")
    out.loc[g, "genus"] = taxon[g]
    out.loc[g, "family"] = taxon[g].map(gen).fillna("")
    f = (rank == "family") & (taxon != "")
    out.loc[f, "family"] = taxon[f]
    return out


def _rank_metrics(true: pd.Series, called: pd.Series) -> dict:
    """accuracy and macro precision/recall/F1 over the true taxa (no call = __none__, excluded from labels)."""
    y_true, y_pred = true.to_numpy(), np.where(called.to_numpy() == "", NONE, called.to_numpy())
    labels = sorted(set(y_true) - {NONE})
    p, r, f, _ = precision_recall_fscore_support(y_true, y_pred, labels=labels, average="macro", zero_division=0)
    return {"accuracy": float((y_true == y_pred).mean()), "precision": float(p), "recall": float(r), "f1": float(f)}


def evaluate(predictions: Path, truth: Path, reference_taxonomy: Path, out_path: Path,
             probabilities: Path | None = None) -> Path:
    """Writes out_path (metrics.tsv); returns it.

    Truth ASVs without a prediction row count as "no call". ECE (15 bins) is reported for method cnn, rank
    species, subset known: by default over the CNN's species-rank calls (confidence = species probability);
    with `probabilities` (probabilities.parquet) over all known ASVs, using the top species probability and
    whether the top species is right (a calibration check of the model itself, independent of tau).
    """
    pred = pd.read_csv(predictions, sep="\t", dtype=str, keep_default_na=False)
    tr = pd.read_csv(truth, sep="\t", dtype=str, keep_default_na=False)
    tax = pd.read_csv(reference_taxonomy, sep="\t", dtype=str, keep_default_na=False)
    tr["subset_known"] = tr["in_reference"].str.lower() == "true"
    top = None
    if probabilities is not None:
        pr = pd.read_parquet(probabilities)
        top = pr.sort_values("prob", ascending=False).drop_duplicates("asv_id").set_index("asv_id")

    rows = []
    for method, p in pred.groupby("method", sort=True):
        p = p.drop_duplicates("asv_id")
        d = tr.merge(p, on="asv_id", how="left")
        missing = int(d["method"].isna().sum())
        if missing:
            log.warning("%s: %d truth ASVs without a prediction are counted as no call", method, missing)
        d["predicted_taxon"], d["rank"] = d["predicted_taxon"].fillna(""), d["rank"].fillna("unresolved")
        d["confidence"] = pd.to_numeric(d["confidence"], errors="coerce")
        lin = predicted_lineage(d, tax)
        for r in RANKS:
            d[f"pred_{r}"] = lin[r]
        for subset, mask in (("known", d["subset_known"]), ("novel", ~d["subset_known"]), ("all", pd.Series(True, index=d.index))):
            sub = d[mask]
            for r in RANKS:
                sub_r = sub[sub[r] != ""]  # truth must have a value at this rank
                row = {"method": method, "rank": r, "subset": subset, "n": len(sub_r), "ece": np.nan}
                if len(sub_r):
                    row.update(_rank_metrics(sub_r[r], sub_r[f"pred_{r}"]))
                    if method == "cnn" and r == "species" and subset == "known":
                        row["ece"] = _cnn_ece(sub_r, top)
                rows.append(row)
            if subset == "novel" and len(sub):
                frac = float((sub["pred_species"] != "").mean())
                log.info("%s: %.1f%% of %d novel ASVs wrongly assigned at species level", method, 100 * frac, len(sub))

    out = pd.DataFrame(rows, columns=COLUMNS)
    out.to_csv(out_path, sep="\t", index=False, lineterminator="\n")
    return Path(out_path)


def _cnn_ece(known: pd.DataFrame, top: pd.DataFrame | None) -> float:
    if top is not None:  # all known ASVs: top species probability vs top species correct
        t = known.join(top[["taxon", "prob"]], on="asv_id").dropna(subset=["prob"])
        return float(expected_calibration_error(t["prob"].to_numpy(), (t["taxon"] == t["species"]).to_numpy()))
    called = known[known["pred_species"] != ""].dropna(subset=["confidence"])
    if not len(called):
        return float("nan")
    return float(expected_calibration_error(called["confidence"].to_numpy(), (called["pred_species"] == called["species"]).to_numpy()))


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--predictions", type=Path, required=True)
    p.add_argument("--truth", type=Path, required=True)
    p.add_argument("--reference-taxonomy", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--probabilities", type=Path, help="probabilities.parquet: ECE over all known ASVs")
    a = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    evaluate(a.predictions, a.truth, a.reference_taxonomy, a.out, a.probabilities)


if __name__ == "__main__":
    main()
