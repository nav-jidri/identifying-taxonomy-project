"""FastAPI server: one route per path in docs/API_CONTRACT.md, each calling src/api/service.py."""

import os
from io import StringIO

from fastapi import FastAPI, File, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response

from src.api import report, service, upload

app = FastAPI(title="eDNA taxonomy API")
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://localhost:3000"],
                   allow_methods=["*"], allow_headers=["*"])


def _call(fn, *args, **kw):
    try:
        return fn(*args, **kw)
    except service.NotReady as e:
        raise HTTPException(409, str(e)) from e
    except KeyError as e:
        raise HTTPException(404, str(e.args[0]) if e.args else "not found") from e


@app.get("/api/health")
def health():
    return {"status": "ok", "species_info_mode": os.environ.get("SPECIES_INFO_MODE", "live_first")}


@app.get("/api/summary")
def summary():
    return service.summary()


@app.get("/api/datasets")
def datasets():
    return service.list_datasets()


@app.post("/api/datasets")
async def upload_dataset(fasta: UploadFile = File(...), counts: UploadFile | None = File(None),
                         samples: UploadFile | None = File(None)):
    try:
        i = upload.create_upload(fasta.filename or "upload.fasta", await fasta.read(),
                                 await counts.read() if counts else None, await samples.read() if samples else None)
    except upload.UploadError as e:
        raise HTTPException(400, str(e)) from e
    return {"id": i}


@app.get("/api/datasets/{dataset_id}/status")
def status(dataset_id: str):
    return _call(service.status, dataset_id)


@app.get("/api/datasets/{dataset_id}/overview")
def overview(dataset_id: str):
    return _call(service.overview, dataset_id)


@app.get("/api/datasets/{dataset_id}/species")
def species(dataset_id: str):
    return _call(service.species_list, dataset_id)


@app.get("/api/species/{name}")
def species_detail(name: str, dataset: str = Query(...)):
    return _call(service.species_detail, dataset, name)  # underscores or spaces


@app.get("/api/datasets/{dataset_id}/unknowns")
def unknowns(dataset_id: str):
    return _call(service.unknowns, dataset_id)


@app.get("/api/datasets/{dataset_id}/biodiversity")
def biodiversity(dataset_id: str):
    return _call(service.biodiversity, dataset_id)


@app.get("/api/performance")
def performance():
    return service.performance()


@app.get("/api/datasets/{dataset_id}/report-summary")
def report_summary(dataset_id: str):
    return _call(service.report_summary, dataset_id)


@app.get("/api/datasets/{dataset_id}/report.csv")
def report_csv(dataset_id: str):
    df = _call(service.report_rows, dataset_id)
    buf = StringIO()
    df.to_csv(buf, index=False)
    return Response(buf.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{dataset_id}_report.csv"'})


@app.get("/api/datasets/{dataset_id}/report.pdf")
def report_pdf(dataset_id: str):
    pdf = _call(report.make_pdf, dataset_id)
    return Response(pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{dataset_id}_report.pdf"'})
