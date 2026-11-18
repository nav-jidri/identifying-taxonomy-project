"""Service layer: one plain function per API endpoint, JSON-ready dicts matching docs/API_CONTRACT.md.

Every number is computed from the run files; nothing is typed in. "Our model" = cnn_verified, "CNN only" = cnn,
probabilistic = CNN soft diversity.
"""

import json
import math
import re
from functools import lru_cache
from pathlib import Path

import pandas as pd

from src.species_info.lookup import CACHE_DIR, get_info

SHARED = Path("shared_data")
UPLOADS = Path("data/runs/uploads")
METHOD_NAMES = {"cnn_verified": "Our model", "cnn": "CNN only", "mmseqs2": "MMseqs2", "blast": "BLAST"}
BUILTIN = {
    "florida_real": {"name": "Mosquito Lagoon, Florida", "location": "Atlantic coast of Florida, USA",
                     "description": "Real eDNA water samples, 12S MiFish-U marker.", "is_simulated": False,
                     "citation": "Kumar et al. 2022, PLoS ONE, PRJNA767409", "run_dir": "runs/real_run",
                     "input_dir": "real"},
    "mock_sim": {"name": "Simulated community", "location": "Simulated sampling sites (no real location)",
                 "description": "Simulated eDNA communities with known composition, including species missing from the reference.",
                 "is_simulated": True, "citation": None, "run_dir": "runs/mock_run", "input_dir": "runs/mock"},
}
INFO_KEYS = ["name", "accepted_name", "also_known_as", "rank", "common_name", "common_names", "class", "order", "family",
             "habitat", "description", "description_source", "image_url", "image_credit_url", "top_countries",
             "occurrence_count", "iucn", "iucn_code", "monotypic_of", "links", "data_source", "cached_at"]


def _num(x):
    return None if x is None or (isinstance(x, float) and math.isnan(x)) else float(x)


def _tsv(path: Path) -> pd.DataFrame:
    return pd.read_csv(path, sep="\t", keep_default_na=False, dtype=str) if path.exists() else pd.DataFrame()


# ---------- dataset registry and loading ----------

def _registry() -> dict[str, dict]:
    reg = {k: dict(v, run_dir=SHARED / v["run_dir"], input_dir=SHARED / v["input_dir"]) for k, v in BUILTIN.items()}
    for f in sorted(UPLOADS.glob("*/dataset.json")):
        d = json.loads(f.read_text())
        d.setdefault("location", ""); d.setdefault("description", ""); d.setdefault("is_simulated", False)
        d.setdefault("citation", None)
        d["run_dir"] = Path(d.get("run_dir", f.parent / "run")); d["input_dir"] = Path(d.get("input_dir", f.parent))
        d["upload_dir"] = f.parent
        reg[d.get("id", f.parent.name)] = d
    return reg


def _meta(dataset_id: str) -> dict:
    reg = _registry()
    if dataset_id not in reg:
        raise KeyError(f"unknown dataset: {dataset_id}")
    return reg[dataset_id]


class _Data:
    """All files of one dataset, loaded once."""

    def __init__(self, meta: dict):
        run, inp = meta["run_dir"], meta["input_dir"]
        self.meta = meta
        p = _tsv(run / "predictions.tsv")
        p["confidence"] = pd.to_numeric(p["confidence"], errors="coerce")
        self.pred = {m: g.set_index("asv_id") for m, g in p.groupby("method")}
        t = _tsv(inp / "asv_table.tsv")
        t["read_count"] = pd.to_numeric(t["read_count"])
        self.table = t
        s = _tsv(inp / "samples.tsv")
        s = s[s["sample_id"].isin(t["sample_id"])]
        sm = _tsv(inp / "sample_map.tsv")
        self.site = dict(zip(sm["sample_id"], sm["site"])) if len(sm) else {}
        self.samples = s.set_index("sample_id")
        self.diversity = _tsv(run / "diversity.tsv")
        self.umap = _tsv(run / "novelty_umap.tsv" if (run / "novelty_umap.tsv").exists() else run / "novelty" / "novelty_umap.tsv")
        self.truth_div = _tsv(inp / "diversity_truth.tsv")
        self.reads_by_asv = t.groupby("asv_id")["read_count"].sum()
        self.samples_by_asv = t.groupby("asv_id")["sample_id"].agg(lambda x: sorted(set(x)))


_cache: dict[str, _Data] = {}


class NotReady(RuntimeError):
    pass


def _data(dataset_id: str) -> _Data:
    if dataset_id not in _cache:
        if status(dataset_id)["state"] != "done":
            raise NotReady(f"dataset {dataset_id} is not ready yet")
        _cache[dataset_id] = _Data(_meta(dataset_id))
    return _cache[dataset_id]


def clear_cache() -> None:
    _cache.clear()
    _reference.cache_clear()


@lru_cache(maxsize=1)
def _reference() -> pd.DataFrame:
    return _tsv(SHARED / "reference" / "reference_taxonomy.tsv")


def _verify_identity() -> float:
    f = SHARED / "models" / "v2" / "config.json"
    return float(json.loads(f.read_text()).get("verify_identity", 0.97)) if f.exists() else 0.97


# ---------- species info ----------

def _info(name: str, rank: str, mode: str | None = "cache_only") -> dict:
    i = get_info(name, rank, mode=mode, cache_dir=CACHE_DIR)
    return {k: i.get(k) for k in INFO_KEYS}


def _common(name: str, rank: str = "species") -> str | None:
    return _info(name, rank)["common_name"]


def _singular(common: str) -> str:
    c = common.lower()
    if re.search(r"(sses|ches|shes|xes|zes)$", c):
        return c[:-2]
    if c.endswith("ies"):
        return c[:-3] + "y"
    return c[:-1] if c.endswith("s") and not c.endswith("ss") else c


def _label(rank: str, taxon: str | None, family: str | None) -> str:
    """Genus: the family's common name + genus; family: its own common name. Never a species' common name."""
    if not taxon:
        return "Unidentified fish DNA"
    fam_common = _common(family, "family") if family else None
    c = _singular(fam_common) if fam_common else None
    if rank == "genus":
        return f"Likely {'an' if c[0] in 'aeiou' else 'a'} {c} (genus {taxon})" if c else f"Likely genus {taxon}"
    return f"Likely from the {c} family ({taxon})" if c else f"Likely family {taxon}"


# ---------- helpers on calls ----------

def _calls(d: _Data, method: str = "cnn_verified") -> pd.DataFrame:
    """One row per ASV (index asv_id) with reads."""
    p = d.pred.get(method, pd.DataFrame()).copy()
    p["reads"] = d.reads_by_asv.reindex(p.index).fillna(0).astype(int)
    return p


def _species_rows(d: _Data) -> pd.DataFrame:
    p = _calls(d)
    return p[(p["status"] == "assigned") & (p["rank"] == "species")]


def _dataset(dataset_id: str) -> dict:
    m = _meta(dataset_id)
    if status(dataset_id)["state"] != "done":  # unfinished upload: count from its inputs
        t = _tsv(m["input_dir"] / "asv_table.tsv")
        return {"id": dataset_id, "name": m["name"], "location": m["location"], "description": m["description"],
                "is_simulated": bool(m["is_simulated"]), "citation": m["citation"],
                "n_samples": int(t["sample_id"].nunique()) if len(t) else 0, "n_asvs": int(t["asv_id"].nunique()) if len(t) else 0}
    d = _data(dataset_id)
    return {"id": dataset_id, "name": m["name"], "location": m["location"], "description": m["description"],
            "is_simulated": bool(m["is_simulated"]), "citation": m["citation"],
            "n_samples": int(d.table["sample_id"].nunique()), "n_asvs": int(len(d.pred.get("cnn_verified", [])))}


# ---------- endpoints ----------

def summary() -> dict:
    return {"reference_species": int(_reference()["species"].nunique()), "methods": list(METHOD_NAMES.values())}


def list_datasets() -> list[dict]:
    return [_dataset(k) for k in _registry()]


def status(dataset_id: str) -> dict:
    m = _meta(dataset_id)
    f = m.get("upload_dir", Path("/nonexistent")) / "status.json"
    if f.exists():
        s = json.loads(f.read_text())
        return {"state": s.get("state", "queued"), "step": s.get("step"), "progress": float(s.get("progress", 0)),
                "message": s.get("message")}
    return {"state": "done", "step": None, "progress": 1.0, "message": None}


def species_list(dataset_id: str) -> list[dict]:
    d = _data(dataset_id)
    sp = _species_rows(d)
    out = []
    for name, g in sp.groupby("predicted_taxon"):
        reads = int(g["reads"].sum())
        info = _info(name, "species")
        w = g["reads"] if reads else pd.Series(1, index=g.index)
        out.append({"name": name, "common_name": info["common_name"], "family": info["family"] or _family_of(name),
                    "image_url": info["image_url"],
                    "n_samples": len({s for a in g.index for s in d.samples_by_asv.get(a, [])}), "reads": reads,
                    "confidence": float((g["confidence"] * w).sum() / w.sum()), "verified": True})  # cnn_verified keeps only verified species calls
    return sorted(out, key=lambda c: -c["reads"])


def _family_of(species: str) -> str | None:
    t = _reference()
    r = t[t["species"] == species]
    return r["family"].iat[0] if len(r) else None


def _genus_family(genus: str) -> str | None:
    t = _reference()
    r = t[t["genus"] == genus]
    return r["family"].mode().iat[0] if len(r) else None


def _sample_points(d: _Data) -> list[dict]:
    reads = d.table.groupby("sample_id")["read_count"].sum()
    out = []
    for sid, r in reads.items():
        s = d.samples.loc[sid] if sid in d.samples.index else None
        out.append({"sample_id": sid, "site": d.site.get(sid),
                    "lat": _num(s["latitude"]) if s is not None and s["latitude"] != "" else None,
                    "lon": _num(s["longitude"]) if s is not None and s["longitude"] != "" else None,
                    "date": (s["date"] or None) if s is not None else None, "reads": int(r)})
    return out


def _top_dna(p: pd.DataFrame, n: int = 5) -> list[dict]:
    """Most abundant taxa at any rank (species, genus or family calls)."""
    g = p[p["predicted_taxon"] != ""].groupby(["predicted_taxon", "rank"])["reads"].sum().sort_values(ascending=False).head(n)
    return [{"taxon": t, "rank": r, "common_name": _common(t, r), "reads": int(x)} for (t, r), x in g.items()]


def overview(dataset_id: str) -> dict:
    d = _data(dataset_id)
    p, sp = _calls(d), _species_rows(d)
    low = p[p["status"] == "low_confidence"]
    top = sp.groupby("predicted_taxon")["reads"].sum().sort_values(ascending=False).head(10)
    agreement = None
    if "mmseqs2" in d.pred:
        m = d.pred["mmseqs2"]["predicted_taxon"].where(d.pred["mmseqs2"]["rank"] == "species")
        both = sp.index.intersection(m[m.notna() & (m != "")].index)
        agreement = {"compared_with": METHOD_NAMES["mmseqs2"], "shared_species_calls": int(len(both)),
                     "agree": int((sp.loc[both, "predicted_taxon"] == m.loc[both]).sum())}
    return {"dataset": _dataset(dataset_id),
            "counts": {"species": int(sp["predicted_taxon"].nunique()),
                       "genus_or_family": int(low["predicted_taxon"].nunique()),
                       "unknown_groups": len(unknowns(dataset_id)["groups"]),
                       "samples": int(d.table["sample_id"].nunique())},
            "samples": _sample_points(d),
            "top_species": [{"name": n, "common_name": _common(n), "reads": int(r)} for n, r in top.items()],
            "top_dna": _top_dna(p),
            "agreement": agreement}


def species_detail(dataset_id: str, name: str, mode: str | None = None) -> dict:
    name = name.replace("_", " ")
    d = _data(dataset_id)
    sp = _species_rows(d)
    g = sp[sp["predicted_taxon"] == name]
    if g.empty:
        raise KeyError(f"{name} is not a species call of {dataset_id}")
    reads = int(g["reads"].sum())
    w = g["reads"] if reads else pd.Series(1, index=g.index)
    sam = d.table[d.table["asv_id"].isin(g.index)].groupby("sample_id")["read_count"].sum()
    pts = {s["sample_id"]: s for s in _sample_points(d)}
    top_asv = g["reads"].idxmax()
    others = []
    for m in ("cnn", "mmseqs2", "blast"):
        r = d.pred.get(m, pd.DataFrame())
        if top_asv not in r.index:
            continue
        row = r.loc[top_asv]
        called = row["predicted_taxon"] or None
        others.append({"method": METHOD_NAMES[m], "call": called, "rank": row["rank"],
                       "identity": float(row["confidence"]) if m != "cnn" and called else None,
                       "agrees": row["rank"] == "species" and called == name})
    return {"info": _info(name, "species", mode=mode),
            "in_dataset": {"total_reads": reads, "confidence": float((g["confidence"] * w).sum() / w.sum()),
                           "verified": True,
                           "samples": [{"sample_id": s, "lat": pts[s]["lat"], "lon": pts[s]["lon"], "reads": int(r)}
                                       for s, r in sam.items()],
                           "other_methods": others}}


def unknowns(dataset_id: str) -> dict:
    d = _data(dataset_id)
    p = _calls(d)
    u = p[p["status"].isin(["low_confidence", "unresolved"])].copy()
    cl = d.umap.set_index("asv_id")["cluster_id"].astype(int) if len(d.umap) else pd.Series(dtype=int)
    u["cluster"] = cl.reindex(u.index)
    blast = d.pred.get("blast", pd.DataFrame())
    thr = _verify_identity()
    keyed = {}
    for a, r in u.iterrows():
        c = r["cluster"]
        key = f"cluster_{int(c)}" if pd.notna(c) and c >= 0 else (
            f"{r['rank']}_{r['predicted_taxon'].replace(' ', '_')}" if r["predicted_taxon"] else "unidentified")
        keyed.setdefault(key, []).append(a)
    groups, member_group = [], {}
    for key, asvs in sorted(keyed.items()):
        g = u.loc[asvs]
        called = g[g["predicted_taxon"] != ""]
        if len(called):
            taxon = called["predicted_taxon"].mode().iat[0]
            rank = called.loc[called["predicted_taxon"] == taxon, "rank"].iat[0]
        else:
            taxon, rank = None, "unresolved"
        info = _info(taxon, rank) if taxon else None
        family = taxon if rank == "family" else (_genus_family(taxon) or info["family"]) if rank == "genus" else None
        ids = [a for a in asvs if a in blast.index]
        best = float(blast.loc[ids, "confidence"].max()) if ids else None
        groups.append({"group_id": key, "label": _label(rank, taxon, family), "rank": rank, "taxon": taxon, "family": family,
                       "info": info, "confidence": float(g["confidence"].mean()), "best_identity": best,
                       "possibly_novel": best is None or best < thr, "n_asvs": len(asvs), "reads": int(g["reads"].sum()),
                       "samples": sorted({s for a in asvs for s in d.samples_by_asv.get(a, [])})})
        member_group.update({a: key for a in asvs})
    pts = [{"x": float(r.x), "y": float(r.y), "group_id": member_group[r.asv_id]}
           for r in d.umap.itertuples() if r.asv_id in member_group]
    return {"groups": sorted(groups, key=lambda g: -g["reads"]), "points": pts}


def _dv(r) -> dict:
    return {"richness": float(r["richness"]), "shannon": float(r["shannon"]), "simpson": float(r["simpson"])}


def biodiversity(dataset_id: str) -> dict:
    d = _data(dataset_id)
    dv = d.diversity.set_index(["sample_id", "method", "mode"])
    truth = d.truth_div.set_index("sample_id") if len(d.truth_div) else None
    out = []
    for s in _sample_points(d):
        sid = s["sample_id"]
        get = lambda m, mode: _dv(dv.loc[(sid, m, mode)])  # noqa: E731
        out.append({"sample_id": sid, "lat": s["lat"], "lon": s["lon"],
                    "values": {"our_model": get("cnn_verified", "hard"), "probabilistic": get("cnn", "soft"),
                               "mmseqs2": get("mmseqs2", "hard"), "blast": get("blast", "hard")},
                    "truth": _dv(truth.loc[sid]) if truth is not None and sid in truth.index else None})
    return {"has_truth": truth is not None, "samples": out}


def performance() -> dict:
    run, mock = SHARED / "runs" / "mock_run", SHARED / "runs" / "mock"
    met = _tsv(run / "metrics.tsv")
    met = met[met["subset"] == "all"].set_index(["method", "rank"])["accuracy"].astype(float)
    truth = _tsv(mock / "truth.tsv")
    pred = _tsv(run / "predictions.tsv")
    novel = set(truth.loc[truth["in_reference"].str.lower() == "false", "asv_id"])
    leak = {m: float(((g["rank"] == "species") & g["asv_id"].isin(novel))[g["asv_id"].isin(novel)].mean())
            for m, g in pred.groupby("method")}
    comparison = [{"method": METHOD_NAMES[m], "species": float(met[(m, "species")]), "genus": float(met[(m, "genus")]),
                   "family": float(met[(m, "family")]), "unknown_named_as_known": leak[m]} for m in METHOD_NAMES]
    res = _tsv(SHARED / "runs" / "completeness" / "results.tsv")
    for c in ("R", "accuracy", "shannon_abs_err"):
        res[c] = pd.to_numeric(res[c], errors="coerce")
    res["completeness"] = res["fraction"].astype(float).rsub(1.0).round(2)  # fraction of reference species kept
    acc = res[(res["subset"] == "all") & res["rank"].isin(["species", "genus"])]
    acc = acc.groupby(["completeness", "method", "rank"])["accuracy"].mean().unstack("rank").reset_index()
    est = {("cnn", "hard"): "CNN only", ("cnn", "soft"): "Probabilistic", ("mmseqs2", "hard"): "MMseqs2", ("blast", "hard"): "BLAST"}
    err = res[res["rank"] == ""].dropna(subset=["shannon_abs_err"])
    err = err.groupby(["completeness", "method", "mode"])["shannon_abs_err"].mean().reset_index()
    a0, a6 = acc[(acc["method"] == "cnn") & (acc["completeness"] == 1.0)]["species"].iat[0], \
        acc[(acc["method"] == "cnn") & (acc["completeness"] == acc["completeness"].min())]["species"].iat[0]
    return {"comparison": comparison,
            "completeness_note": "Completeness experiment run with the CNN; our model's verification step was not part of it.",
            "completeness": [{"completeness": float(r.completeness), "method": METHOD_NAMES.get(r.method, r.method),
                              "species": float(r.species), "genus": float(r.genus)} for r in acc.itertuples()],
            "diversity_error": [{"completeness": float(r.completeness), "estimate": est[(r.method, r.mode)],
                                 "shannon_error": float(r.shannon_abs_err)} for r in err.itertuples()
                                if (r.method, r.mode) in est],
            "limitations": [
                f"On simulated communities, {leak['cnn_verified']:.0%} of species missing from the reference are still named "
                f"as a known species by our model ({leak['mmseqs2']:.0%} for MMseqs2, {leak['blast']:.0%} for BLAST).",
                f"The reference is incomplete: when only {acc['completeness'].min():.0%} of its species are kept, species-level "
                f"accuracy of the CNN falls from {a0:.0%} to {a6:.0%}.",
                "Read counts are only a rough proxy for abundance (PCR bias), so diversity values are approximate.",
                "The reference-completeness experiment was run for the CNN and the alignment baselines, not for the verified model."]}


def report_summary(dataset_id: str) -> dict:
    d, ov = _data(dataset_id), overview(dataset_id)
    sp = _species_rows(d)
    top = []
    for n, g in sp.groupby("predicted_taxon"):
        top.append({"name": n, "common_name": _common(n), "n_samples": len({s for a in g.index for s in d.samples_by_asv.get(a, [])}),
                    "reads": int(g["reads"].sum())})
    return {"dataset": ov["dataset"], "counts": ov["counts"], "top_species": sorted(top, key=lambda t: -t["reads"])[:10],
            "unknown_groups": [{"label": g["label"], "n_asvs": g["n_asvs"], "reads": g["reads"]}
                               for g in unknowns(dataset_id)["groups"]],
            "diversity": [{"sample_id": s["sample_id"], "our_model": s["values"]["our_model"],
                           "probabilistic": s["values"]["probabilistic"]} for s in biodiversity(dataset_id)["samples"]]}


def report_rows(dataset_id: str) -> pd.DataFrame:
    """Taxa called by our model (species, genus or family) with samples, reads, confidence."""
    d = _data(dataset_id)
    p = _calls(d)
    p = p[p["predicted_taxon"] != ""]
    rows = []
    for (taxon, rank), g in p.groupby(["predicted_taxon", "rank"]):
        reads = int(g["reads"].sum())
        w = g["reads"] if reads else pd.Series(1, index=g.index)
        rows.append({"scientific_name": taxon, "common_name": _common(taxon, rank) or "", "rank": rank,
                     "samples": len({x for a in g.index for x in d.samples_by_asv.get(a, [])}), "reads": reads,
                     "confidence": round(float((g["confidence"] * w).sum() / w.sum()), 4),
                     "verified": bool((g["status"] == "assigned").all() and rank == "species")})
    return pd.DataFrame(rows, columns=["scientific_name", "common_name", "rank", "samples", "reads", "confidence", "verified"]
                        ).sort_values("reads", ascending=False)
