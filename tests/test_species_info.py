import json

import pandas as pd

from src.species_info import lookup, sources
from src.species_info.prefill import prefill

KEYS = {"name", "rank", "common_names", "family", "order", "class", "habitat", "description", "description_source",
        "image_url", "image_page_url", "occurrence_count", "top_countries", "iucn", "links", "fetched_at", "sources_ok"}


def fake(monkeypatch, gbif=True, worms=True, wiki=True, calls=None):
    def count(n, v):
        if calls is not None:
            calls.append(n)
        return v
    monkeypatch.setattr(sources, "gbif", lambda n: count("gbif", {"key": 1, "family": "Fam", "order": "Ord", "class": None,
                        "common_names": ["White mullet"], "occurrence_count": 5, "top_countries": [{"country": "US", "records": 5}],
                        "iucn": None} if gbif else None))
    monkeypatch.setattr(sources, "worms", lambda n: count("worms", {"marine": True, "brackish": None, "freshwater": False, "url": "w", "class": "Teleostei",
                        "order": None, "family": None} if worms else None))
    monkeypatch.setattr(sources, "wikipedia", lambda n: count("wiki", {"extract": "text", "image_url": "i", "page_url": "p"} if wiki else None))


def test_schema_and_cache_hit(monkeypatch, tmp_path):
    calls = []
    fake(monkeypatch, calls=calls)
    a = lookup.get_info("Mugil curema", "species", tmp_path)
    assert set(a) == KEYS and a["sources_ok"] == ["gbif", "worms", "wikipedia"]
    assert a["class"] == "Teleostei" and a["habitat"]["brackish"] is None and a["links"]["fishbase"].endswith("Mugil-curema.html")
    n = len(calls)
    assert lookup.get_info("Mugil curema", "species", tmp_path) == a and len(calls) == n  # no new network
    assert json.loads((tmp_path / "species" / "Mugil_curema.json").read_text()) == a


def test_all_fail_not_cached(monkeypatch, tmp_path):
    fake(monkeypatch, False, False, False)
    a = lookup.get_info("Nothing here", "species", tmp_path)
    assert set(a) == KEYS and a["sources_ok"] == [] and not list(tmp_path.rglob("*.json"))


def test_genus_family_no_fishbase(monkeypatch, tmp_path):
    fake(monkeypatch)
    assert lookup.get_info("Mugil", "genus", tmp_path)["links"]["fishbase"] is None
    assert (tmp_path / "family").exists() is False
    assert lookup.get_info("Ariidae", "family", tmp_path)["rank"] == "family" and (tmp_path / "family" / "Ariidae.json").exists()


def test_prefill_adds_genus_and_family(monkeypatch, tmp_path):
    fake(monkeypatch)
    p = tmp_path / "p.tsv"
    pd.DataFrame([("a", "cnn", "Mugil curema", "species"), ("b", "cnn", "", "unresolved"), ("c", "blast", "X y", "species")],
                 columns=["asv_id", "method", "predicted_taxon", "rank"]).to_csv(p, sep="\t", index=False)
    s = prefill([p], ["cnn"], tmp_path)
    assert s == {"found": 3, "partial": 0, "failed": 0, "taxa": 3}
    assert (tmp_path / "genus" / "Mugil.json").exists() and (tmp_path / "family" / "Fam.json").exists()
