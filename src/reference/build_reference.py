"""Build the 12S MiFish-U reference database from NCBI (contract: AI_CONTEXT.md section 5)."""

import argparse
import logging
import re
import socket
import subprocess
import tempfile
import time
from collections import defaultdict
from http.client import IncompleteRead
from pathlib import Path

import pandas as pd
from Bio import Entrez, SeqIO
from Bio.Seq import UndefinedSequenceError

log = logging.getLogger(__name__)

QUERY = (
    '(12S[Title] OR "complete genome"[Title] OR mitochondrion[Title]) AND '
    "(Actinopterygii[Organism] OR Chondrichthyes[Organism]) AND 150:20000[SLEN] "
    "AND mitochondrion[Filter]"
)
# MiFish-U forward primer ... reverse complement of the reverse primer (verify against Miya et al. 2015)
ADAPTER = "GTCGGTAAAACTCGTGCCAGC...CAAACTGGGATTAGATACCCCACTATG"
MIN_LEN, MAX_LEN = 140, 220
RANKS = ["genus", "family", "order", "class"]
BAD_NAME = re.compile(r"\b(sp|cf|aff|spp|nr)\b\.?|\d", re.IGNORECASE)


def is_binomial(name: str) -> bool:
    return len(name.split()) == 2 and not BAD_NAME.search(name)


def download_genbank(cache_dir: Path, email: str, api_key: str | None, max_records: int | None) -> list[Path]:
    """esearch + efetch in batches of 200; raw batches cached so re-runs skip the network."""
    Entrez.email, Entrez.api_key = email, api_key
    socket.setdefaulttimeout(60)  # Entrez has no timeout; a stalled connection would hang forever
    pause = 0.1 if api_key else 0.34
    cache_dir.mkdir(parents=True, exist_ok=True)
    search = Entrez.read(Entrez.esearch(db="nucleotide", term=QUERY, usehistory="y", retmax=0))
    total = int(search["Count"])
    if max_records:
        total = min(total, max_records)
    log.info("NCBI matches: %d (fetching %d)", int(search["Count"]), total)
    def fetch(start: int, n: int, tries: int) -> str:
        for attempt in range(tries):  # NCBI drops or stalls connections now and then
            try:
                data = Entrez.efetch(
                    db="nucleotide", rettype="gb", retmode="text", retstart=start, retmax=n,
                    webenv=search["WebEnv"], query_key=search["QueryKey"]).read()
                data = data.decode() if isinstance(data, bytes) else data
                if not data.startswith("LOCUS"):  # NCBI error pages must not be cached as batches
                    raise OSError(f"not GenBank: {data[:80]!r}")
                time.sleep(pause)
                return data
            except (IncompleteRead, OSError) as e:
                log.warning("fetch %d+%d failed (%s), retry %d/%d", start, n, e, attempt + 1, tries)
                time.sleep(5 * (attempt + 1))
        raise OSError(f"fetch {start}+{n} failed {tries} times")

    files = []
    for start in range(0, total, 200):
        path = cache_dir / f"batch_{start:07d}.gb"
        if not path.exists():
            n = min(200, total - start)
            try:
                data = fetch(start, n, 3)
            except OSError:  # big responses get truncated: fall back to pieces of 25
                data = "".join(fetch(start + i, min(25, n - i), 5) for i in range(0, n, 25))
            path.write_text(data)
        files.append(path)
    return files


def parse_genbank(paths: list[Path]) -> list[dict]:
    recs = []
    for path in paths:
        for r in SeqIO.parse(path, "genbank"):
            src = next((f for f in r.features if f.type == "source"), None)
            if src is None:
                continue
            taxid = next((x.split(":")[1] for x in src.qualifiers.get("db_xref", []) if x.startswith("taxon:")), "")
            try:
                seq = str(r.seq).upper()
            except UndefinedSequenceError:  # CON/contig records carry no sequence
                continue
            recs.append({"accession": r.id, "organism": r.annotations.get("organism", ""),
                         "taxid": taxid, "seq": seq})
    return recs


def extract_inserts(recs: list[dict]) -> list[dict]:
    """Trim MiFish-U primers with cutadapt (both orientations); keep 140-220 bp inserts."""
    with tempfile.TemporaryDirectory() as tmp:
        fin, fout = Path(tmp, "in.fasta"), Path(tmp, "out.fasta")
        fin.write_text("".join(f">{r['accession']}\n{r['seq']}\n" for r in recs))
        try:
            subprocess.run(
                ["cutadapt", "-g", ADAPTER, "--discard-untrimmed", "-e", "0.15", "--revcomp",
                 "-m", str(MIN_LEN), "-M", str(MAX_LEN), "-o", str(fout), str(fin)],
                check=True, capture_output=True, text=True)
        except FileNotFoundError as e:
            raise RuntimeError("cutadapt not found: run via `uv run` (it is a project dependency)") from e
        inserts = {r.id.split()[0]: str(r.seq).upper() for r in SeqIO.parse(fout, "fasta")}
    return [{**r, "seq": inserts[r["accession"]]} for r in recs if r["accession"] in inserts]


def fetch_lineages(taxids: list[str], email: str, api_key: str | None) -> dict[str, dict]:
    Entrez.email, Entrez.api_key = email, api_key
    pause = 0.1 if api_key else 0.34
    out = {}
    for i in range(0, len(taxids), 200):
        batch = taxids[i:i + 200]
        for t in Entrez.read(Entrez.efetch(db="taxonomy", id=",".join(batch), retmode="xml")):
            lin = {x["Rank"]: x["ScientificName"] for x in t.get("LineageEx", [])}
            for tid in [t["TaxId"], *t.get("AkaTaxIds", [])]:  # merged taxids resolve to the new record
                out[str(tid)] = lin
        time.sleep(pause)
    return out


def dedup(recs: list[dict]) -> tuple[list[dict], list[dict]]:
    """Same seq + same species -> keep one; same seq in several species -> drop all, report."""
    by_seq = defaultdict(list)
    for r in recs:
        by_seq[r["seq"]].append(r)
    kept, ambiguous = [], []
    for group in by_seq.values():
        if len({r["species"] for r in group}) > 1:
            ambiguous += group
        else:
            kept.append(min(group, key=lambda r: r["accession"]))
    return sorted(kept, key=lambda r: r["accession"]), ambiguous


def build_from_records(recs: list[dict], lineages: dict[str, dict], out_dir: Path, log_lines: list[str]) -> None:
    """Steps 4-6 on records that already have primer-trimmed inserts."""
    full = []
    for r in recs:
        lin = lineages.get(r["taxid"], {})
        if lin.get("genus") and lin.get("family"):
            full.append({**r, "species": r["organism"], **{k: lin.get(k, "") for k in RANKS}})
    log_lines.append(f"with genus+family lineage: {len(full)}")
    kept, ambiguous = dedup(full)
    log_lines.append(f"ambiguous (shared across species, dropped): {len(ambiguous)}")
    log_lines.append(f"after dedup: {len(kept)}; species: {len({r['species'] for r in kept})}")
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "reference.fasta").write_text("".join(f">{r['accession']}\n{r['seq']}\n" for r in kept))
    cols = ["accession", "species", *RANKS]
    pd.DataFrame(kept, columns=cols).to_csv(out_dir / "reference_taxonomy.tsv", sep="\t", index=False)
    pd.DataFrame(ambiguous, columns=cols).to_csv(out_dir / "ambiguous.tsv", sep="\t", index=False)
    (out_dir / "build_log.txt").write_text("\n".join(log_lines) + "\n")


def build(out_dir: Path, email: str, api_key: str | None = None, max_records: int | None = None,
          cache_dir: Path | None = None) -> None:
    cache_dir = cache_dir or out_dir / "genbank_cache"
    recs = parse_genbank(download_genbank(cache_dir, email, api_key, max_records))
    lines = [f"parsed records: {len(recs)}"]
    recs = [r for r in recs if is_binomial(r["organism"]) and r["taxid"]]
    lines.append(f"binomial species names: {len(recs)}")
    recs = extract_inserts(recs)
    lines.append(f"MiFish-U inserts {MIN_LEN}-{MAX_LEN} bp: {len(recs)}")
    lineages = fetch_lineages(sorted({r["taxid"] for r in recs}), email, api_key)
    build_from_records(recs, lineages, out_dir, lines)
    log.info("\n".join(lines))


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out-dir", type=Path, required=True)
    p.add_argument("--email", required=True, help="required by NCBI")
    p.add_argument("--api-key")
    p.add_argument("--max-records", type=int)
    p.add_argument("--cache-dir", type=Path)
    a = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    build(a.out_dir, a.email, a.api_key, a.max_records, a.cache_dir)


if __name__ == "__main__":
    main()
