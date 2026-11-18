"""Convert make_asv.sh output (wide OTU table + ASV fasta) into the sample-set contract files."""

import argparse
import logging
from pathlib import Path

import pandas as pd
from Bio import SeqIO

log = logging.getLogger(__name__)
SAMPLE_COLS = ["sample_id", "latitude", "longitude", "date", "depth_m"]


def to_contract(table: Path, asv_fasta: Path, metadata: Path | None, dataset: str, out_dir: Path,
                min_reads: int = 0) -> None:
    wide = pd.read_csv(table, sep="\t", index_col=0)
    wide.index.name = "asv_id"
    depth = wide.sum()
    for sid in depth[depth < min_reads].index:
        log.warning("dropping sample %s: %d reads < %d", sid, depth[sid], min_reads)
    wide = wide.loc[:, depth >= min_reads]
    long = wide.reset_index().melt(id_vars="asv_id", var_name="sample_id", value_name="read_count")
    long = long[long["read_count"] > 0].sort_values(["asv_id", "sample_id"])

    out_dir.mkdir(parents=True, exist_ok=True)
    long.to_csv(out_dir / "asv_table.tsv", sep="\t", index=False)
    used = set(long["asv_id"])
    with open(out_dir / "asv.fasta", "w") as f:
        for r in SeqIO.parse(asv_fasta, "fasta"):
            if r.id in used:
                f.write(f">{r.id}\n{str(r.seq).upper()}\n")

    samples = pd.DataFrame({"sample_id": sorted(wide.columns)})
    if metadata is not None:
        meta = pd.read_csv(metadata, dtype=str)
        samples = samples.merge(meta[SAMPLE_COLS], on="sample_id", how="left")
    for col in SAMPLE_COLS[1:]:
        if col not in samples:
            samples[col] = ""
    missing = samples[samples[SAMPLE_COLS[1:]].isna().any(axis=1) | (samples[SAMPLE_COLS[1:]] == "").any(axis=1)]
    for sid in missing["sample_id"]:
        log.warning("metadata missing or incomplete for sample %s", sid)
    samples["dataset"] = dataset
    samples[SAMPLE_COLS + ["dataset"]].fillna("").to_csv(out_dir / "samples.tsv", sep="\t", index=False)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--table", type=Path, required=True, help="table.tsv from make_asv.sh")
    p.add_argument("--asv-fasta", type=Path, required=True)
    p.add_argument("--metadata", type=Path, help="CSV: sample_id,latitude,longitude,date,depth_m")
    p.add_argument("--dataset", required=True)
    p.add_argument("--out-dir", type=Path, required=True)
    p.add_argument("--min-reads", type=int, default=0, help="drop samples with fewer total reads")
    a = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    to_contract(a.table, a.asv_fasta, a.metadata, a.dataset, a.out_dir, a.min_reads)


if __name__ == "__main__":
    main()
