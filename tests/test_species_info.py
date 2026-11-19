import json

import pandas as pd
import pytest

from src.species_info import lookup, sources
from src.species_info.prefill import prefill

KEYS = {"name", "rank", "accepted_name", "also_known_as", "common_name", "common_names", "family", "order", "class", "habitat",
        "description", "description_source", "image_url", "image_credit_url", "top_countries", "occurrence_count", "iucn",
        "iucn_code", "monotypic_of", "links", "fetched_at", "sources_ok", "skipped_pages", "data_source", "cached_at"}


def fake(monkeypatch, gbif=True, worms=True, wiki=None, accepted=None, names=("White Mullet", "white mullet", "Josea")):
    G = {"key": 1, "accepted_name": accepted, "family": "Fam", "order": "Ord", "class": None, "common_names": list(names),
         "occurrence_count": 5, "top_countries": [{"country": "United States", "code": "US", "records": 5}],
         "iucn": "Least Concern", "iucn_code": "LC"}
    wiki = wiki if wiki is not None else {"title": "White mullet", "extract": "text", "image_url": "i", "page_url": "p"}
    monkeypatch.setattr(sources, "gbif", lambda n, r, t=4: ({**G, "accepted_name": accepted or n} if gbif else None))
    monkeypatch.setattr(sources, "worms", lambda n, t=4: {"marine": True, "brackish": None, "freshwater": False, "url": "w",
                                                          "class": "Teleostei", "order": None, "family": None} if worms else None)
    monkeypatch.setattr(sources, "wikipedia", lambda n, t=4: wiki)


def test_clean_names_dedupe_and_wiki_first():
    out = lookup.clean_names([" Blueback Mullet", "blueback mullet", "Bluebacked Mullet", "Josea", "Curema Mullet"], "Curema mullet")
    assert out == ["Curema mullet", "Blueback Mullet", "Josea"]
    assert lookup.clean_names(["a  b"], None) == ["a b"]


def test_schema_names_iucn_and_cache_fallback(monkeypatch, tmp_path):
    fake(monkeypatch)
    a = lookup.get_info("Mugil curema", "species", "live_first", tmp_path)
    assert set(a) == KEYS and a["data_source"] == "live" and a["cached_at"] is None
    assert a["common_name"] == "White mullet" and a["common_names"] == ["Josea"]
    assert a["iucn"] == "Least Concern" and a["iucn_code"] == "LC" and a["top_countries"][0]["code"] == "US"
    assert a["class"] == "Teleostei" and a["habitat"]["brackish"] is None and a["image_credit_url"] == "p"
    assert a["links"]["fishbase"].endswith("Mugil-curema.html")
    fake(monkeypatch, gbif=False)  # GBIF down: the GBIF cached copy is kept, WoRMS-only data must not replace it
    b = lookup.get_info("Mugil curema", "species", "live_first", tmp_path)
    assert b["data_source"] == "cache" and b["cached_at"] == a["fetched_at"]
    fake(monkeypatch, gbif=False, worms=False, wiki={"skipped": "x"})
    c = lookup.get_info("Nothing here", "species", "live_first", tmp_path)
    assert c["data_source"] == "unavailable" and set(c) == KEYS and not (tmp_path / "species" / "Nothing_here.json").exists()


def test_cache_only_and_env_override(monkeypatch, tmp_path):
    fake(monkeypatch)
    lookup.get_info("Mugil curema", "species", "live_first", tmp_path)

    def boom(*a, **k):
        raise AssertionError("network used")
    for f in ("gbif", "worms", "wikipedia"):
        monkeypatch.setattr(sources, f, boom)
    assert lookup.get_info("Mugil curema", "species", "cache_only", tmp_path)["data_source"] == "cache"
    assert lookup.get_info("Other x", "species", "cache_only", tmp_path)["data_source"] == "unavailable"
    monkeypatch.setenv("SPECIES_INFO_MODE", "cache_only")
    assert lookup.get_info("Mugil curema", "species", cache_dir=tmp_path)["data_source"] == "cache"  # default mode from env


def test_disambiguation_skipped_and_synonym(monkeypatch, tmp_path):
    fake(monkeypatch, wiki={"skipped": "Mugil (disambiguation)"}, accepted="Mugil newname")
    a = lookup.get_info("Mugil oldname", "species", "live_first", tmp_path)
    assert a["description"] is None and "Mugil (disambiguation)" in a["skipped_pages"]
    assert a["accepted_name"] == "Mugil newname" and a["also_known_as"] == "Mugil oldname"


def test_monotypic_genus_drops_species_common_name(monkeypatch, tmp_path):
    fake(monkeypatch, wiki={"title": "Scale-rayed wrasse", "extract": "The scale-rayed wrasse, Acantholabrus palloni, is a species of wrasse.",
                            "image_url": None, "page_url": "p"}, names=("Scale-rayed Wrasse",))
    g = lookup.get_info("Acantholabrus", "genus", "live_first", tmp_path)
    assert g["monotypic_of"] == "Acantholabrus palloni" and g["common_name"] is None and g["common_names"] == []
    assert lookup.get_info("Acantholabrus", "genus", "cache_only", tmp_path)["links"]["fishbase"] is None


def test_family_lookup(monkeypatch, tmp_path):
    fake(monkeypatch, wiki={"title": "Ariidae", "extract": "Ariidae is a family.", "image_url": None, "page_url": "p"})
    a = lookup.get_info("Ariidae", "family", "live_first", tmp_path)
    assert a["rank"] == "family" and a["monotypic_of"] is None and (tmp_path / "family" / "Ariidae.json").exists()


def test_sources_never_raise_and_country_names(monkeypatch):
    def fail(*a, **k):
        raise OSError("down")
    monkeypatch.setattr(sources.requests, "get", fail)
    assert sources.gbif("x", "species") is None and sources.worms("x") is None and sources.wikipedia("x") is None
    assert sources.country_name("US") == "United States" and sources.country_name("ZZ") == "ZZ"


def test_prefill_adds_genus_and_family(monkeypatch, tmp_path):
    fake(monkeypatch)
    p = tmp_path / "p.tsv"
    pd.DataFrame([("a", "cnn", "Mugil curema", "species"), ("b", "cnn", "", "unresolved"), ("c", "blast", "X y", "species")],
                 columns=["asv_id", "method", "predicted_taxon", "rank"]).to_csv(p, sep="\t", index=False)
    s = prefill([p], ["cnn"], tmp_path)
    assert (s["found"], s["partial"], s["failed"], s["taxa"]) == (3, 0, 0, 3) and "seconds" in s
    assert (tmp_path / "genus" / "Mugil.json").exists() and (tmp_path / "family" / "Fam.json").exists()


def test_taxon_missing_from_gbif_uses_worms_and_wikipedia(monkeypatch, tmp_path):
    fake(monkeypatch, gbif=False)
    a = lookup.get_info("Alpinocottus", "genus", "live_first", tmp_path)
    assert a["data_source"] == "live" and a["sources_ok"] == ["worms", "wikipedia"] and a["class"] == "Teleostei"
    assert a["habitat"]["marine"] is True and a["description"] and (tmp_path / "genus" / "Alpinocottus.json").exists()


def test_unknown_country_zz_dropped_live_and_from_old_cache(monkeypatch, tmp_path):
    counts = [{"name": "US", "count": 9}, {"name": "ZZ", "count": 7}, {"name": "MX", "count": 3}]
    monkeypatch.setattr(sources, "_get", lambda url, t, **kw: (
        {"usageKey": 1, "kingdom": "Animalia", "rank": "SPECIES", "matchType": "EXACT"} if url.endswith("/match")
        else {"count": 19, "facets": [{"counts": counts}]} if "occurrence" in url else {}))
    assert [c["code"] for c in sources.gbif("Mugil curema", "species")["top_countries"]] == ["US", "MX"]
    old = lookup.cache_path("Mugil curema", "species", tmp_path)
    old.parent.mkdir(parents=True)
    old.write_text(json.dumps({"top_countries": [{"country": "ZZ", "code": "ZZ", "records": 7},
                                                 {"country": "Mexico", "code": "MX", "records": 3}]}))
    assert [c["code"] for c in lookup.get_info("Mugil curema", "species", "cache_only", tmp_path)["top_countries"]] == ["MX"]
