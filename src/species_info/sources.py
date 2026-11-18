"""One function per free API. Each returns a dict, or None on any failure (never raises)."""

import logging

import requests

log = logging.getLogger(__name__)
HEADERS = {"User-Agent": "eDNA-taxonomy-student-project"}
TIMEOUT = 6
GBIF = "https://api.gbif.org/v1"


def _get(url: str, **params):
    try:
        r = requests.get(url, params=params or None, headers=HEADERS, timeout=TIMEOUT)
        r.raise_for_status()
        return r.json()
    except Exception as e:  # network, HTTP, JSON: all mean "source unavailable"
        log.debug("GET %s failed: %s", url, e)
        return None


def gbif(name: str) -> dict | None:
    m = _get(f"{GBIF}/species/match", name=name)
    if not m or "usageKey" not in m:
        return None
    key = m["usageKey"]
    out = {"key": key, "name": m.get("canonicalName") or name, "rank": (m.get("rank") or "").lower(),
           "match_type": m.get("matchType"), "order": m.get("order"), "family": m.get("family"),
           "class": m.get("class"), "common_names": [], "occurrence_count": None,
           "top_countries": [], "iucn": None}
    v = _get(f"{GBIF}/species/{key}/vernacularNames", limit=200)
    if v:
        eng = [x["vernacularName"] for x in v.get("results", []) if x.get("language") == "eng"]
        out["common_names"] = list(dict.fromkeys(eng))[:5]
    o = _get(f"{GBIF}/occurrence/search", taxonKey=key, limit=0, facet="country", facetLimit=8)
    if o:
        out["occurrence_count"] = o.get("count")
        out["top_countries"] = [{"country": c["name"], "records": c["count"]}
                                for f in o.get("facets", []) for c in f.get("counts", [])]
    i = _get(f"{GBIF}/species/{key}/iucnRedListCategory")
    if i and i.get("category") not in (None, "NOT_EVALUATED"):
        out["iucn"] = {"category": i["category"], "code": i.get("code")}
    return out


def worms(name: str) -> dict | None:
    recs = _get(f"https://www.marinespecies.org/rest/AphiaRecordsByName/{name}", like="false")
    if not isinstance(recs, list) or not recs:
        return None
    r = next((x for x in recs if x.get("status") == "accepted"), recs[0])
    flag = lambda k: None if r.get(k) is None else bool(r[k])  # noqa: E731
    return {"aphia_id": r.get("AphiaID"), "marine": flag("isMarine"), "brackish": flag("isBrackish"),
            "freshwater": flag("isFreshwater"), "url": r.get("url"), "class": r.get("class"),
            "order": r.get("order"), "family": r.get("family")}


def wikipedia(title: str) -> dict | None:
    j = _get(f"https://en.wikipedia.org/api/rest_v1/page/summary/{title.replace(' ', '_')}")
    if not j or j.get("type") != "standard" or not j.get("extract"):
        return None
    return {"title": j.get("title"), "extract": j["extract"],
            "image_url": (j.get("thumbnail") or {}).get("source"),
            "page_url": (j.get("content_urls") or {}).get("desktop", {}).get("page")}
