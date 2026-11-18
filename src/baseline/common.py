"""Common shared baseline classification logic for MMseqs2 and BLAST.

Implements pure, testable taxonomy assignment, coverage/identity filtering,
LCA resolution, and predictions output formatting per AI_CONTEXT.md specifications.
"""

from collections.abc import Sequence
import hashlib
import logging
from pathlib import Path

from Bio import SeqIO
import numpy as np
import pandas as pd

log = logging.getLogger(__name__)

HIT_COLUMNS = ["query", "target", "pident", "alnlen", "qlen", "bits"]
PREDICTION_COLUMNS = [
    "asv_id",
    "method",
    "predicted_taxon",
    "rank",
    "confidence",
    "status",
    "cluster_id",
]

RANK_ORDER = {"none": 0, "family": 1, "genus": 2, "species": 3}
LEVEL_TO_RANK = {3: "species", 2: "genus", 1: "family", 0: "unresolved"}
LEVEL_TO_STATUS = {
    3: "assigned",
    2: "low_confidence",
    1: "low_confidence",
    0: "unresolved",
}


def normalise_pident(
    val: float | int | pd.Series | np.ndarray,
) -> float | pd.Series | np.ndarray:
    """Normalise percent identity to a 0-100 scale.

    If inputs are given as a fraction in (0, 1], scales by 100.0.
    If values are already in (1, 100], returns them unmodified.
    Zero values remain 0.0.
    """
    if isinstance(val, (int, float)):
        v = float(val)
        return v * 100.0 if 0.0 < v <= 1.0 else v

    if isinstance(val, pd.Series):
        s = val.astype(float)
        if (s > 1.0).any():
            return s
        if (s > 0.0).any():
            return s * 100.0
        return s

    if isinstance(val, np.ndarray):
        arr = val.astype(float)
        if (arr > 1.0).any():
            return arr
        if (arr > 0.0).any():
            return arr * 100.0
        return arr

    return val


def get_train_val_accessions(split_tsv: Path) -> set[str]:
    """Return accessions from split.tsv belonging to train or val splits."""
    df = pd.read_csv(split_tsv, sep="\t", dtype=str, keep_default_na=False)
    if "accession" not in df.columns or "split" not in df.columns:
        raise ValueError(
            f"{split_tsv} must contain 'accession' and 'split' columns"
        )
    return set(df[df["split"].isin(["train", "val"])]["accession"])


def build_database_fasta(reference_dir: Path) -> tuple[str, str]:
    """Build deterministic FASTA content and 12-char hex sha256 hash for train+val sequences.

    Returns:
        tuple of (fasta_content_str, hash_12)
    """
    reference_dir = Path(reference_dir)
    split_path = reference_dir / "split.tsv"
    ref_fasta_path = reference_dir / "reference.fasta"

    if not split_path.exists():
        raise FileNotFoundError(f"Missing split file: {split_path}")
    if not ref_fasta_path.exists():
        raise FileNotFoundError(f"Missing reference FASTA: {ref_fasta_path}")

    train_val_accs = get_train_val_accessions(split_path)
    records = [
        r
        for r in SeqIO.parse(ref_fasta_path, "fasta")
        if r.id in train_val_accs
    ]
    # Deterministic order by accession ID
    records.sort(key=lambda r: r.id)
    fasta_content = "".join(f">{r.id}\n{str(r.seq).upper()}\n" for r in records)
    db_hash = hashlib.sha256(fasta_content.encode("utf-8")).hexdigest()[:12]
    return fasta_content, db_hash


def parse_hits(hits_path: Path) -> pd.DataFrame:
    """Parse blast/mmseqs tabular output into a DataFrame with standard numeric columns.

    Expected columns: query, target, pident, alnlen, qlen, bits.
    """
    hits_path = Path(hits_path)
    if not hits_path.exists() or hits_path.stat().st_size == 0:
        return pd.DataFrame(columns=HIT_COLUMNS).astype({
            "query": str,
            "target": str,
            "pident": float,
            "alnlen": float,
            "qlen": float,
            "bits": float,
        })

    df = pd.read_csv(
        hits_path,
        sep="\t",
        header=None,
        names=HIT_COLUMNS,
        dtype={"query": str, "target": str},
        keep_default_na=False,
    )
    df["pident"] = normalise_pident(
        pd.to_numeric(df["pident"], errors="coerce").fillna(0.0)
    )
    df["alnlen"] = pd.to_numeric(df["alnlen"], errors="coerce").fillna(0.0)
    df["qlen"] = pd.to_numeric(df["qlen"], errors="coerce").fillna(0.0)
    df["bits"] = pd.to_numeric(df["bits"], errors="coerce").fillna(0.0)
    return df


def load_reference_taxonomy(
    reference_taxonomy_tsv: Path,
) -> dict[str, dict[str, str]]:
    """Load reference_taxonomy.tsv into a dictionary mapping accession to taxonomy dict."""
    tax_path = Path(reference_taxonomy_tsv)
    if not tax_path.exists():
        raise FileNotFoundError(f"Taxonomy file not found: {tax_path}")
    df = pd.read_csv(tax_path, sep="\t", dtype=str, keep_default_na=False)
    required = ["accession", "species", "genus", "family"]
    for col in required:
        if col not in df.columns:
            raise ValueError(
                f"reference_taxonomy.tsv missing required column: {col}"
            )
    return df.set_index("accession")[["species", "genus", "family"]].to_dict(
        "index"
    )


def resolve_query_hits(
    raw_hits: pd.DataFrame,
    taxonomy_map: dict[str, dict[str, str]],
) -> tuple[str, str, float, str]:
    """Resolve LCA and identity cap for a single query's hit table.

    Returns:
        tuple of (predicted_taxon, rank, confidence, status)
    """
    if raw_hits.empty:
        return "", "unresolved", 0.0, "unresolved"

    best_raw_pident = float(raw_hits["pident"].max())

    # 1. Coverage filter: alnlen / qlen >= 0.9
    valid_qlen = raw_hits["qlen"] > 0
    cov_mask = (
        valid_qlen & ((raw_hits["alnlen"] / raw_hits["qlen"]) >= 0.9)
    )
    cov_hits = raw_hits[cov_mask]

    if cov_hits.empty:
        # Hits existed but all were filtered out by coverage
        return "", "unresolved", float(best_raw_pident) / 100.0, "unresolved"

    best_cov_pident = float(cov_hits["pident"].max())

    # 2. Within-1% rule: keep hits with pident >= best_pident - 1.0 (1 percentage point absolute)
    kept_hits = cov_hits[cov_hits["pident"] >= (best_cov_pident - 1.0)]
    conf = float(best_cov_pident) / 100.0

    # 3. Check that target accessions exist in reference taxonomy
    targets = kept_hits["target"].tolist()
    missing = [t for t in targets if t not in taxonomy_map]
    if missing:
        raise ValueError(
            f"Target accession '{missing[0]}' not found in reference_taxonomy.tsv"
        )

    # 4. Lowest Common Ancestor (LCA)
    species_set = {taxonomy_map[t]["species"] for t in targets}
    genus_set = {taxonomy_map[t]["genus"] for t in targets}
    family_set = {taxonomy_map[t]["family"] for t in targets}

    if len(species_set) == 1:
        lca_lvl = RANK_ORDER["species"]
    elif len(genus_set) == 1:
        lca_lvl = RANK_ORDER["genus"]
    elif len(family_set) == 1:
        lca_lvl = RANK_ORDER["family"]
    else:
        lca_lvl = RANK_ORDER["none"]

    # 5. Identity cap: species if >= 98, genus if >= 95, family if >= 90, else none
    if best_cov_pident >= 98.0:
        cap_lvl = RANK_ORDER["species"]
    elif best_cov_pident >= 95.0:
        cap_lvl = RANK_ORDER["genus"]
    elif best_cov_pident >= 90.0:
        cap_lvl = RANK_ORDER["family"]
    else:
        cap_lvl = RANK_ORDER["none"]

    # 6. Final rank = lower-resolution of LCA and identity cap
    final_lvl = min(lca_lvl, cap_lvl)
    final_rank = LEVEL_TO_RANK[final_lvl]
    final_status = LEVEL_TO_STATUS[final_lvl]

    if final_lvl == RANK_ORDER["species"]:
        predicted_taxon = next(iter(species_set))
    elif final_lvl == RANK_ORDER["genus"]:
        predicted_taxon = next(iter(genus_set))
    elif final_lvl == RANK_ORDER["family"]:
        predicted_taxon = next(iter(family_set))
    else:
        predicted_taxon = ""

    return predicted_taxon, final_rank, conf, final_status


def classify_from_hits(
    asv_fasta: Path,
    hits_df: pd.DataFrame,
    reference_taxonomy_tsv: Path,
    method: str,
) -> pd.DataFrame:
    """Classify ASVs from a parsed hits DataFrame against reference taxonomy.

    Ensures every ASV in asv_fasta appears in exact FASTA order.
    """
    asv_fasta = Path(asv_fasta)
    if not asv_fasta.exists():
        raise FileNotFoundError(f"ASV fasta file not found: {asv_fasta}")

    records = list(SeqIO.parse(asv_fasta, "fasta"))
    asv_ids = [r.id for r in records]

    taxonomy_map = load_reference_taxonomy(reference_taxonomy_tsv)

    grouped = (
        {q: group for q, group in hits_df.groupby("query")}
        if not hits_df.empty
        else {}
    )

    rows = []
    for asv_id in asv_ids:
        query_hits = grouped.get(asv_id, pd.DataFrame(columns=HIT_COLUMNS))
        taxon, rank, conf, status = resolve_query_hits(query_hits, taxonomy_map)
        rows.append({
            "asv_id": asv_id,
            "method": method,
            "predicted_taxon": taxon,
            "rank": rank,
            "confidence": conf,
            "status": status,
            "cluster_id": "",
        })

    return pd.DataFrame(rows, columns=PREDICTION_COLUMNS)


def write_predictions(predictions_df: pd.DataFrame, out_path: Path) -> Path:
    """Write predictions DataFrame to out_path using tab-separated format with newline terminator."""
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    predictions_df.to_csv(
        out_path, sep="\t", index=False, lineterminator="\n"
    )
    return out_path
