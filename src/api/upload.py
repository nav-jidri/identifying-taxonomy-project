"""Upload handling: validate a FASTA (+ optional counts and samples), run the pipeline in a background thread."""

import io
import json
import logging
import re
import shutil
import threading
import uuid
from pathlib import Path

import pandas as pd

from src.api import service
from src.species_info.prefill import prefill

log = logging.getLogger(__name__)
METHODS = ["cnn", "cnn_verified", "mmseqs2", "blast"]
MAX_SEQS, MIN_LEN, MAX_LEN = 2000, 100, 300
# pipeline log message -> (step shown to the user, progress)
STEPS = [("Starting pipeline", ("Identifying species", 0.15)), ("Clustering unresolved", ("Grouping unknown DNA", 0.4)),
         ("CNN + alignment", ("Checking confidence with alignment", 0.55)), ("Classifying with MMseqs2", ("Checking confidence with alignment", 0.75)),
         ("Classifying with BLASTn", ("Checking confidence with alignment", 0.85)), ("Computing diversity", ("Measuring biodiversity", 0.92))]
_ref_lock = threading.Lock()
LOCAL_REFERENCE = Path("data/reference_v2")


class UploadError(ValueError):
    """Invalid upload; the message is shown to the user (HTTP 400)."""


def parse_fasta(text: str) -> list[tuple[str, str]]:
    recs: list[tuple[str, list[str]]] = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith(">"):
            recs.append((line[1:].split()[0] if line[1:].split() else "", []))
        elif recs:
            recs[-1][1].append(line.upper())
        else:
            raise UploadError("The FASTA file must start with a '>' header line.")
    if not recs:
        raise UploadError("No sequences found in the FASTA file.")
    out = [(i, "".join(s)) for i, s in recs]
    if len(out) > MAX_SEQS:
        raise UploadError(f"Too many sequences: {len(out)} (maximum {MAX_SEQS:,}).")
    ids = [i for i, _ in out]
    if "" in ids:
        raise UploadError("A sequence has an empty name.")
    dup = sorted({i for i in ids if ids.count(i) > 1})
    if dup:
        raise UploadError(f"Sequence names must be unique; repeated: {', '.join(dup[:5])}.")
    for i, s in out:
        if not re.fullmatch(r"[ACGTN]+", s):
            raise UploadError(f"Sequence {i} contains letters other than A, C, G, T, N.")
        if not MIN_LEN <= len(s) <= MAX_LEN:
            raise UploadError(f"Sequence {i} is {len(s)} bp long; sequences must be {MIN_LEN}-{MAX_LEN} bp.")
    return out


def _table(data: bytes, what: str, required: list[str]) -> pd.DataFrame:
    try:
        df = pd.read_csv(io.BytesIO(data), sep=None, engine="python", dtype=str, keep_default_na=False)
    except Exception as e:
        raise UploadError(f"The {what} could not be read as a table ({e}).") from e
    missing = [c for c in required if c not in df.columns]
    if missing:
        raise UploadError(f"The {what} needs the column(s): {', '.join(missing)}.")
    return df


def build_inputs(fasta: bytes, counts: bytes | None, samples: bytes | None, dataset_id: str):
    """Returns (records, asv_table, samples) as DataFrames in the contract formats."""
    try:
        recs = parse_fasta(fasta.decode("utf-8"))
    except UnicodeDecodeError as e:
        raise UploadError("The FASTA file is not valid text.") from e
    ids = {i for i, _ in recs}
    if counts is None:
        table = pd.DataFrame({"asv_id": [i for i, _ in recs], "sample_id": "uploaded", "read_count": 1})
    else:
        table = _table(counts, "counts table", ["asv_id", "sample_id", "read_count"])[["asv_id", "sample_id", "read_count"]]
        unknown = sorted(set(table["asv_id"]) - ids)
        if unknown:
            raise UploadError(f"The counts table names sequences missing from the FASTA: {', '.join(unknown[:5])}.")
        try:
            table["read_count"] = pd.to_numeric(table["read_count"]).astype(int)
        except ValueError as e:
            raise UploadError("read_count must be whole numbers.") from e
        table = table[table["read_count"] > 0]
        if table.empty:
            raise UploadError("The counts table has no rows with read_count > 0.")
    ids_used = set(table["asv_id"])
    recs = [(i, s) for i, s in recs if i in ids_used]
    sids = sorted(set(table["sample_id"]))
    cols = ["sample_id", "latitude", "longitude", "date", "depth_m"]
    if samples is None:
        sm = pd.DataFrame({"sample_id": sids})
    else:
        sm = _table(samples, "samples sheet", ["sample_id"])
        if not sm["sample_id"].isin(sids).any():  # otherwise every location would be dropped without a word
            if counts is None:
                raise UploadError("The sample-locations sheet needs the read-counts table too: the counts say which "
                                  "sequences come from which sample.")
            raise UploadError(f"None of the sample IDs in the sample-locations sheet (e.g. '{sm['sample_id'].iat[0]}') "
                              f"appear in the read-counts table (e.g. '{sids[0]}').")
        sm = sm[sm["sample_id"].isin(sids)].drop_duplicates("sample_id")
    for c in cols:
        if c not in sm.columns:
            sm[c] = ""
    sm = pd.concat([sm[cols], pd.DataFrame({"sample_id": [s for s in sids if s not in set(sm["sample_id"])]})]).fillna("")
    for c, lo, hi in (("latitude", -90, 90), ("longitude", -180, 180)):
        v = sm[c].astype(str).str.strip()
        bad = v[(v != "") & ~pd.to_numeric(v, errors="coerce").between(lo, hi)]
        if len(bad):
            raise UploadError(f"{c} must be a number between {lo} and {hi} (got '{bad.iat[0]}').")
    sm["dataset"] = dataset_id
    return recs, table, sm[cols + ["dataset"]].astype(str)


def reference_dir() -> Path:
    """data/reference_v2 if present, else assembled from shared_data/reference + shared_data/models/v2."""
    if (LOCAL_REFERENCE / "model" / "model.pt").exists():
        return LOCAL_REFERENCE
    out = service.UPLOADS / "_reference_v2"
    with _ref_lock:
        if not (out / "model" / "model.pt").exists():
            out.mkdir(parents=True, exist_ok=True)
            for f in ("reference.fasta", "reference_taxonomy.tsv", "split.tsv"):
                shutil.copy2(service.SHARED / "reference" / f, out / f)
            shutil.copytree(service.SHARED / "models" / "v2", out / "model", dirs_exist_ok=True)
    return out


def _status(d: Path, state: str, step: str | None, progress: float, message: str | None = None) -> None:
    tmp = d / "status.json.tmp"
    tmp.write_text(json.dumps({"state": state, "step": step, "progress": progress, "message": message}))
    tmp.replace(d / "status.json")


class _StepHandler(logging.Handler):
    def __init__(self, d: Path):
        super().__init__()
        self.d, self.tid = d, threading.get_ident()

    def emit(self, record: logging.LogRecord) -> None:
        if record.thread != self.tid:
            return
        msg = record.getMessage()
        for key, (step, prog) in STEPS:
            if key in msg:
                _status(self.d, "running", step, prog)


def _job(d: Path) -> None:
    from src.pipeline.run import run_pipeline  # imported late: pulls in torch

    pl = logging.getLogger("src.pipeline.run")
    h = _StepHandler(d)
    old = pl.level
    pl.addHandler(h)
    pl.setLevel(logging.INFO)
    try:
        run_pipeline(d / "asv.fasta", d / "asv_table.tsv", d / "samples.tsv", reference_dir(), d / "run", methods=METHODS)
        _status(d, "done", None, 1.0)
    except Exception as e:  # shown to the user
        log.exception("upload %s failed", d.name)
        _status(d, "error", None, 0.0, str(e))
        return
    finally:
        pl.removeHandler(h)
        pl.setLevel(old)
    service.clear_cache()
    threading.Thread(target=_prefill, args=(d,), daemon=True).start()  # species info for the new taxa; never blocks "done"


def _prefill(d: Path) -> None:
    try:
        prefill([d / "run" / "predictions.tsv"], ["cnn_verified", "mmseqs2", "blast"], only_missing=True)
    except Exception:
        log.exception("species info prefill failed for %s", d.name)


def create_upload(filename: str, fasta: bytes, counts: bytes | None = None, samples: bytes | None = None,
                  background: bool = True) -> str:
    """Validate and start processing. Raises UploadError on invalid input."""
    dataset_id = "upload_" + uuid.uuid4().hex[:8]
    recs, table, sm = build_inputs(fasta, counts, samples, dataset_id)
    d = service.UPLOADS / dataset_id
    d.mkdir(parents=True)
    (d / "asv.fasta").write_text("".join(f">{i}\n{s}\n" for i, s in recs))
    table.to_csv(d / "asv_table.tsv", sep="\t", index=False, lineterminator="\n")
    sm.to_csv(d / "samples.tsv", sep="\t", index=False, lineterminator="\n")
    name = re.sub(r"[_\-]+", " ", Path(filename or "upload").stem).strip() or "Uploaded DNA"
    (d / "dataset.json").write_text(json.dumps({
        "id": dataset_id, "name": name, "location": "", "is_simulated": False, "citation": None,
        "description": f"Uploaded DNA sequences ({len(recs)} sequences, {table['sample_id'].nunique()} sample(s)).",
        "run_dir": str(d / "run"), "input_dir": str(d)}))
    _status(d, "queued", "Reading DNA sequences", 0.05)
    (threading.Thread(target=_job, args=(d,), daemon=True).start() if background else _job(d))
    return dataset_id
