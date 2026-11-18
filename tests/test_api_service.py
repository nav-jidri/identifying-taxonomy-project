import pytest

from src.api import export, service as s

NUM = (int, float)


def is_info(i):
    assert set(i) == set(s.INFO_KEYS)
    assert i["rank"] in ("species", "genus", "family") and i["data_source"] in ("live", "cache", "unavailable")
    assert isinstance(i["common_names"], list) and set(i["habitat"]) == {"marine", "brackish", "freshwater"}
    assert all(set(c) == {"country", "code", "records"} for c in i["top_countries"])
    assert set(i["links"]) == {"gbif", "worms", "wikipedia", "fishbase"}


def is_dv(v):
    assert set(v) == {"richness", "shannon", "simpson"} and all(isinstance(x, float) for x in v.values())


@pytest.fixture(autouse=True)
def cache_only(monkeypatch):
    monkeypatch.setenv("SPECIES_INFO_MODE", "cache_only")  # tests never touch the network


def test_summary_and_datasets():
    a = s.summary()
    assert isinstance(a["reference_species"], int) and a["reference_species"] > 1000
    assert a["methods"] == ["Our model", "CNN only", "MMseqs2", "BLAST"]
    ds = s.list_datasets()
    assert [d["id"] for d in ds[:2]] == ["florida_real", "mock_sim"]
    d = ds[0]
    assert d["citation"].startswith("Kumar") and d["is_simulated"] is False and ds[1]["is_simulated"] is True
    assert all(isinstance(d[k], int) for d in ds for k in ("n_samples", "n_asvs"))


@pytest.mark.parametrize("i", ["florida_real", "mock_sim"])
def test_dataset_endpoints(i):
    assert s.status(i) == {"state": "done", "step": None, "progress": 1.0, "message": None}
    o = s.overview(i)
    assert set(o) == {"dataset", "counts", "samples", "top_species", "top_dna", "agreement"}
    assert set(o["counts"]) == {"species", "genus_or_family", "unknown_groups", "samples"}
    assert o["counts"]["samples"] == len(o["samples"]) == o["dataset"]["n_samples"]
    assert len(o["top_dna"]) == 5
    assert all(set(p) == {"sample_id", "site", "lat", "lon", "date", "reads"} and isinstance(p["reads"], int) for p in o["samples"])
    assert set(o["agreement"]) == {"compared_with", "shared_species_calls", "agree"}
    assert o["agreement"]["agree"] <= o["agreement"]["shared_species_calls"]
    cards = s.species_list(i)
    assert len(cards) == o["counts"]["species"]
    for c in cards:
        assert set(c) == {"name", "common_name", "family", "image_url", "n_samples", "reads", "confidence", "verified"}
        assert 0 <= c["confidence"] <= 1 and isinstance(c["verified"], bool) and isinstance(c["reads"], int)
    assert [c["reads"] for c in cards] == sorted((c["reads"] for c in cards), reverse=True)
    u = s.unknowns(i)
    assert len(u["groups"]) == o["counts"]["unknown_groups"]
    for g in u["groups"]:
        assert set(g) == {"group_id", "label", "rank", "taxon", "family", "info", "confidence", "best_identity", "possibly_novel",
                          "n_asvs", "reads", "samples"}
        assert g["rank"] in ("genus", "family", "unresolved") and g["label"].startswith(("Likely", "Unidentified"))
        if g["info"]:
            is_info(g["info"])
    ids = {g["group_id"] for g in u["groups"]}
    assert all(set(p) == {"x", "y", "group_id"} and p["group_id"] in ids for p in u["points"])
    b = s.biodiversity(i)
    assert b["has_truth"] is (i == "mock_sim") and len(b["samples"]) == o["counts"]["samples"]
    for r in b["samples"]:
        assert set(r["values"]) == {"our_model", "probabilistic", "mmseqs2", "blast"}
        [is_dv(v) for v in r["values"].values()]
        is_dv(r["truth"]) if b["has_truth"] else r["truth"] is None
    rep = s.report_summary(i)
    assert set(rep) == {"dataset", "counts", "top_species", "unknown_groups", "diversity"}
    assert len(rep["diversity"]) == len(b["samples"]) and len(rep["top_species"]) <= 10
    assert all(set(t) == {"name", "common_name", "n_samples", "reads"} for t in rep["top_species"])


@pytest.mark.parametrize("i", ["florida_real", "mock_sim"])
def test_species_detail(i):
    name = s.species_list(i)[0]["name"]
    d = s.species_detail(i, name.replace(" ", "_"), mode="cache_only")
    is_info(d["info"])
    x = d["in_dataset"]
    assert set(x) == {"total_reads", "confidence", "verified", "samples", "other_methods"}
    assert x["total_reads"] == sum(r["reads"] for r in x["samples"]) == s.species_list(i)[0]["reads"]
    assert {m["method"] for m in x["other_methods"]} <= {"CNN only", "MMseqs2", "BLAST"}
    assert all(set(m) == {"method", "call", "rank", "identity", "agrees"} for m in x["other_methods"])
    with pytest.raises(KeyError):
        s.species_detail(i, "Not_a_species", mode="cache_only")


def test_performance():
    p = s.performance()
    assert [c["method"] for c in p["comparison"]] == ["Our model", "CNN only", "MMseqs2", "BLAST"]
    assert all(0 <= c[k] <= 1 for c in p["comparison"] for k in ("species", "genus", "family", "unknown_named_as_known"))
    assert {c["completeness"] for c in p["completeness"]} == {1.0, 0.8, 0.6, 0.4}
    assert {e["estimate"] for e in p["diversity_error"]} == {"CNN only", "Probabilistic", "MMseqs2", "BLAST"}
    assert p["limitations"] and all(isinstance(x, str) for x in p["limitations"])


def test_unknown_dataset_and_upload_registry(tmp_path, monkeypatch):
    with pytest.raises(KeyError):
        s.status("nope")
    up = tmp_path / "up1"
    up.mkdir(parents=True)
    (up / "dataset.json").write_text('{"id": "up1", "name": "Mine"}')
    (up / "status.json").write_text('{"state": "running", "step": "classify", "progress": 0.5}')
    monkeypatch.setattr(s, "UPLOADS", tmp_path)
    assert s.status("up1") == {"state": "running", "step": "classify", "progress": 0.5, "message": None}


def test_export(tmp_path):
    r = export.export(tmp_path)
    assert (tmp_path / "datasets" / "florida_real" / "overview.json").exists() and (tmp_path / "summary.json").exists()
    assert r["files"] > 100
