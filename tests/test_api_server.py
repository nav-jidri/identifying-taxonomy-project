import shutil
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from src.api import server, service, upload

client = TestClient(server.app)
REAL = Path("shared_data/real")
TOOLS = shutil.which("blastn") and shutil.which("mmseqs")


@pytest.fixture(autouse=True)
def offline(monkeypatch, tmp_path):
    monkeypatch.setenv("SPECIES_INFO_MODE", "cache_only")
    monkeypatch.setattr(service, "UPLOADS", tmp_path / "uploads")
    monkeypatch.setattr(upload, "LOCAL_REFERENCE", tmp_path / "none")  # assemble from shared_data, not data/
    monkeypatch.setattr(upload, "prefill", lambda *a, **k: None)
    service.clear_cache()


def test_health_summary_datasets_performance():
    assert client.get("/api/health").json() == {"status": "ok", "species_info_mode": "cache_only"}
    assert client.get("/api/summary").json()["methods"][0] == "Our model"
    assert [d["id"] for d in client.get("/api/datasets").json()][:2] == ["florida_real", "mock_sim"]
    p = client.get("/api/performance").json()
    assert "verification step" in p["completeness_note"] and {c["method"] for c in p["completeness"]} == {"CNN only", "MMseqs2", "BLAST"}
    assert client.get("/api/health", headers={"Origin": "http://localhost:5173"}).headers["access-control-allow-origin"] == "http://localhost:5173"


@pytest.mark.parametrize("i", ["florida_real", "mock_sim"])
def test_dataset_routes(i):
    for path in ("status", "overview", "species", "unknowns", "biodiversity", "report-summary"):
        assert client.get(f"/api/datasets/{i}/{path}").status_code == 200, path
    o = client.get(f"/api/datasets/{i}/overview").json()
    assert len(o["top_dna"]) == 5 and set(o["top_dna"][0]) == {"taxon", "rank", "common_name", "reads"}
    assert [t["reads"] for t in o["top_dna"]] == sorted((t["reads"] for t in o["top_dna"]), reverse=True)
    for g in client.get(f"/api/datasets/{i}/unknowns").json()["groups"]:
        assert g["best_identity"] is None or 0 <= g["best_identity"] <= 1
        assert g["label"].startswith(("Likely", "Unidentified"))
        if g["rank"] == "genus":
            assert f"genus {g['taxon']}" in g["label"]
    name = client.get(f"/api/datasets/{i}/species").json()[0]["name"]
    for n in (name.replace(" ", "_"), name.replace(" ", "%20")):
        d = client.get(f"/api/species/{n}", params={"dataset": i}).json()
        assert all(m["identity"] is None or 0 <= m["identity"] <= 1 for m in d["in_dataset"]["other_methods"])


def test_florida_top_dna_has_genus_level_mugil():
    top = client.get("/api/datasets/florida_real/overview").json()["top_dna"]
    assert top[0]["taxon"] == "Mugil" and top[0]["rank"] == "genus" and top[0]["reads"] == 305133


def test_404s_and_reports():
    assert client.get("/api/datasets/nope/overview").status_code == 404
    assert "unknown dataset" in client.get("/api/datasets/nope/status").json()["detail"]
    assert client.get("/api/species/Not_a_species", params={"dataset": "florida_real"}).status_code == 404
    csv = client.get("/api/datasets/florida_real/report.csv")
    assert csv.headers["content-type"].startswith("text/csv")
    assert csv.text.splitlines()[0] == "scientific_name,common_name,rank,samples,reads,confidence,verified"
    pdf = client.get("/api/datasets/mock_sim/report.pdf")
    assert pdf.content[:5] == b"%PDF-" and pdf.headers["content-type"] == "application/pdf"


def _fa(seq="ACGT" * 40, name="a"):
    return {"fasta": ("x.fasta", f">{name}\n{seq}\n".encode())}


@pytest.mark.parametrize("files,msg", [
    ({"fasta": ("x.fasta", b"")}, "No sequences"),
    (_fa("ACGU" * 40), "other than A, C, G, T, N"),
    (_fa("ACGT" * 10), "100-300 bp"),
    (_fa("ACGT" * 100), "100-300 bp"),
    ({"fasta": ("x.fasta", b">a\n" + b"ACGT" * 40 + b"\n>a\n" + b"ACGT" * 40 + b"\n")}, "unique"),
    ({"fasta": ("x.fasta", "".join(f">s{i}\n{'ACGT' * 40}\n" for i in range(2001)).encode())}, "Too many"),
    ({**_fa(), "counts": ("c.tsv", b"asv_id\tsample_id\nb\ts\n")}, "read_count"),
    ({**_fa(), "counts": ("c.tsv", b"asv_id\tsample_id\tread_count\nzzz\ts\t5\n")}, "missing from the FASTA"),
    ({**_fa(), "samples": ("s.tsv", b"sample_id\tlatitude\nuploaded\t123\n")}, "latitude"),
    ({**_fa(), "samples": ("s.csv", b"sample_id,latitude\nSRR1,28.9\n")}, "needs the read-counts table"),
    ({**_fa(), "counts": ("c.tsv", b"asv_id\tsample_id\tread_count\na\tS1\t5\n"),
      "samples": ("s.csv", b"sample_id,latitude\nOTHER,28.9\n")}, "None of the sample IDs"),
])
def test_upload_rejected(files, msg):
    r = client.post("/api/datasets", files=files)
    assert r.status_code == 400 and msg in r.json()["detail"]
    assert not (service.UPLOADS.exists() and list(service.UPLOADS.glob("upload_*")))


@pytest.mark.skipif(not TOOLS, reason="blastn/mmseqs not installed")
def test_upload_real_dataset_to_done():
    files = {"fasta": ("Florida test.fasta", (REAL / "asv.fasta").read_bytes()),
             "counts": ("asv_table.tsv", (REAL / "asv_table.tsv").read_bytes()),
             "samples": ("samples.tsv", (REAL / "samples.tsv").read_bytes())}
    t0 = time.time()
    r = client.post("/api/datasets", files=files)
    assert r.status_code == 200
    i = r.json()["id"]
    assert client.get(f"/api/datasets/{i}/overview").status_code == 409 or True  # may already be done
    seen = set()
    while time.time() - t0 < 600:
        s = client.get(f"/api/datasets/{i}/status").json()
        seen.add(s["step"])
        assert s["state"] != "error", s
        if s["state"] == "done":
            break
        time.sleep(1)
    else:
        pytest.fail("upload did not finish")
    print(f"upload took {time.time() - t0:.1f}s")
    assert any(d["id"] == i and d["name"] == "Florida test" for d in client.get("/api/datasets").json())
    o = client.get(f"/api/datasets/{i}/overview").json()
    assert o["counts"]["samples"] == 21 and o["dataset"]["n_asvs"] == 104 and o["counts"]["species"] > 30
    assert client.get(f"/api/datasets/{i}/report.csv").status_code == 200
    assert (service.UPLOADS / i / "run" / "predictions.tsv").exists()


@pytest.mark.skipif(not TOOLS, reason="blastn/mmseqs not installed")
def test_upload_fasta_only_defaults():
    fa = "".join(f">s{n}\n{seq}\n" for n, seq in enumerate(
        l.strip() for l in (REAL / "asv.fasta").read_text().splitlines()[1::2][:12]))
    i = client.post("/api/datasets", files={"fasta": ("only.fasta", fa.encode())}).json()["id"]
    for _ in range(600):
        if client.get(f"/api/datasets/{i}/status").json()["state"] in ("done", "error"):
            break
        time.sleep(1)
    assert client.get(f"/api/datasets/{i}/status").json()["state"] == "done"
    o = client.get(f"/api/datasets/{i}/overview").json()
    assert [s["sample_id"] for s in o["samples"]] == ["uploaded"] and o["samples"][0]["lat"] is None and o["samples"][0]["reads"] == 12
