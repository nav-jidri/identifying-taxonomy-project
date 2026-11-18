"""cnn_verified: keep a CNN species call only if the ASV aligns to a reference sequence of that species.

Rule per ASV, starting from the CNN call: a species call S is kept if at least one train+val reference sequence
of S aligns to the ASV with identity >= id_min and coverage (alignment length / query length) >= 0.9 (BLASTn
megablast against the baselines' cached train+val database). Otherwise the call falls back exactly like
classify(): genus probability sum vs tau_genus, then family vs tau_family, else unresolved. Genus, family and
unresolved CNN calls are unchanged. confidence = CNN probability at the reported rank.
"""

import argparse
import json
import logging
import shutil
import subprocess
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

from src.baseline.blast import ensure_blast_database
from src.baseline.common import parse_hits
from src.models.classify import assign_rank, cnn_probabilities

log = logging.getLogger(__name__)
CANDIDATES = (0.93, 0.94, 0.95, 0.96, 0.97, 0.975, 0.98, 0.985, 0.99)
MIN_COVERAGE = 0.9
DEFAULT_ID_MIN = 0.98
COLUMNS = ["asv_id", "method", "predicted_taxon", "rank", "confidence", "status", "cluster_id"]


def blast_hits(asv_fasta: Path, reference_dir: Path, max_target_seqs: int = 1000) -> pd.DataFrame:
    """All megablast hits of the ASVs against the train+val database (many targets, so a species' own
    sequences are seen even when relatives crowd the top hits). Columns: query, target, pident, alnlen, qlen, bits."""
    if shutil.which("blastn") is None:
        raise RuntimeError("blastn not found in PATH. Install with: brew install blast")
    db = ensure_blast_database(Path(reference_dir))
    with tempfile.TemporaryDirectory() as td:
        out = Path(td) / "hits.tsv"
        cmd = ["blastn", "-task", "megablast", "-db", str(db), "-query", str(asv_fasta),
               "-max_target_seqs", str(max_target_seqs), "-evalue", "1e-5",
               "-outfmt", "6 qseqid sseqid pident length qlen bitscore", "-out", str(out)]
        try:
            subprocess.run(cmd, check=True, capture_output=True, text=True)
        except subprocess.CalledProcessError as e:
            raise RuntimeError(f"blastn failed with exit code {e.returncode}:\n{e.stderr}") from e
        return parse_hits(out)


def best_identity(hits: pd.DataFrame, accession_species: dict[str, str], called: dict[str, str]) -> dict[str, float]:
    """Per ASV: best identity (0-1) over covered hits (coverage >= 0.9) whose target belongs to the species the
    CNN called; 0.0 if there is none. `called` maps asv_id -> CNN species (species-rank calls only)."""
    best = {a: 0.0 for a in called}
    if hits.empty:
        return best
    h = hits[(hits["qlen"] > 0) & (hits["alnlen"] / hits["qlen"] >= MIN_COVERAGE)].copy()
    h["species"] = h["target"].map(accession_species)
    h = h[h["species"] == h["query"].map(called)]
    for q, v in h.groupby("query")["pident"].max().items():
        best[q] = float(v) / 100.0
    return best


def verify_rows(ids: list[str], probs: np.ndarray, species: list[str], genus_of: np.ndarray, genera: list[str],
                family_of: np.ndarray, families: list[str], tau: float, tau_genus: float, tau_family: float,
                best_id: dict[str, float], id_min: float) -> list[tuple]:
    rows = []
    for asv_id, p in zip(ids, probs):
        taxon, rank, conf, status = assign_rank(p, species, genus_of, genera, family_of, families, tau,
                                                tau_genus, tau_family)
        if rank == "species" and best_id.get(asv_id, 0.0) < id_min:  # unverified: redo the call without species
            taxon, rank, conf, status = assign_rank(p, species, genus_of, genera, family_of, families, np.inf,
                                                    tau_genus, tau_family)
        rows.append((asv_id, "cnn_verified", taxon, rank, conf, status, ""))
    return rows


def _prepare(asv_fasta: Path, reference_dir: Path, tau: float):
    ids, probs, species, genus_of, genera, family_of, families, cfg = cnn_probabilities(asv_fasta, reference_dir)
    tg, tf = cfg.get("tau_genus", tau), cfg.get("tau_family", tau)
    tax = pd.read_csv(Path(reference_dir) / "reference_taxonomy.tsv", sep="\t", dtype=str)
    acc_species = dict(zip(tax["accession"], tax["species"]))
    called = {a: species[int(p.argmax())] for a, p in zip(ids, probs) if p.max() >= tau}
    best = best_identity(blast_hits(asv_fasta, reference_dir), acc_species, called)
    return (ids, probs, species, genus_of, genera, family_of, families, tau, tg, tf, best), cfg


def classify(asv_fasta: Path, reference_dir: Path, out_dir: Path, tau: float = 0.7, id_min: float | None = None) -> Path:
    """Writes out_dir/predictions.tsv (method cnn_verified). id_min defaults to config.json verify_identity
    (0.98 if absent). Returns the predictions path."""
    args, cfg = _prepare(asv_fasta, reference_dir, tau)
    id_min = id_min if id_min is not None else cfg.get("verify_identity", DEFAULT_ID_MIN)
    rows = verify_rows(*args[:-1], args[-1], id_min)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    pred = out_dir / "predictions.tsv"
    pd.DataFrame(rows, columns=COLUMNS).to_csv(pred, sep="\t", index=False, lineterminator="\n")
    log.info("cnn_verified: %d ASVs, id_min %.3f", len(rows), id_min)
    return pred


def tune_identity(asv_fasta: Path, truth: Path, reference_dir: Path, tau: float | None = None,
                  candidates: tuple[float, ...] = CANDIDATES, save: bool = True) -> tuple[float, pd.DataFrame]:
    """Choose id_min on a validation mock by the balanced species score
    0.5 * (known correct at species + novel not named at species); ties go to the lowest value.
    Saves verify_identity in reference_dir/model/config.json if save."""
    cfg_path = Path(reference_dir) / "model" / "config.json"
    tau = tau if tau is not None else json.loads(cfg_path.read_text())["tau"]
    args, _ = _prepare(asv_fasta, reference_dir, tau)
    tr = pd.read_csv(truth, sep="\t", dtype=str)
    known = tr["in_reference"].str.lower() == "true"
    sweep = []
    for c in candidates:
        d = pd.DataFrame(verify_rows(*args[:-1], args[-1], c), columns=COLUMNS).merge(tr, on="asv_id")
        sp = d["rank"] == "species"
        kc = float(((d["predicted_taxon"] == d["species"]) & sp)[known.values].mean())
        nn = float((~sp)[~known.values].mean())
        sweep.append({"id_min": c, "known_correct": kc, "novel_not_named": nn, "score": 0.5 * (kc + nn)})
    table = pd.DataFrame(sweep)
    best = float(max(sweep, key=lambda r: (round(r["score"], 12), -r["id_min"]))["id_min"])
    if save:
        cfg = json.loads(cfg_path.read_text())
        cfg["verify_identity"], cfg["verify_sweep"] = best, sweep
        cfg_path.write_text(json.dumps(cfg, indent=1))
    return best, table


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--asv-fasta", type=Path, required=True)
    p.add_argument("--reference-dir", type=Path, required=True)
    p.add_argument("--out-dir", type=Path, help="classify: write predictions.tsv here")
    p.add_argument("--tau", type=float, default=0.7)
    p.add_argument("--id-min", type=float, default=None)
    p.add_argument("--candidates", type=float, nargs="+", default=list(CANDIDATES), help="id_min values to sweep")
    p.add_argument("--tune-truth", type=Path, help="tune id_min on this truth.tsv (validation mock) and save it")
    a = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    if a.tune_truth:
        best, table = tune_identity(a.asv_fasta, a.tune_truth, a.reference_dir, None if a.tau == 0.7 else a.tau, tuple(a.candidates))
        print(table.round(4).to_string(index=False), f"\nverify_identity = {best}")
    if a.out_dir:
        classify(a.asv_fasta, a.reference_dir, a.out_dir, a.tau, a.id_min)


if __name__ == "__main__":
    main()
