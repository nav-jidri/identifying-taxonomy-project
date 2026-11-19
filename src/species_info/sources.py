"""One function per free API. Each returns a dict, or None on any failure (never raises)."""

import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pycountry
import requests

log = logging.getLogger(__name__)
HEADERS = {"User-Agent": "eDNA-taxonomy-student-project"}
TIMEOUT = 4
_WIKI_SLOTS = threading.Semaphore(2)  # Wikipedia answers 429 when hit by many threads at once
GBIF = "https://api.gbif.org/v1"
BACKBONE = "d7dddbf4-2cf0-4f39-9b2a-bb099caae36c"
IUCN = {"LEAST_CONCERN": "Least Concern", "NEAR_THREATENED": "Near Threatened", "VULNERABLE": "Vulnerable",
        "ENDANGERED": "Endangered", "CRITICALLY_ENDANGERED": "Critically Endangered", "DATA_DEFICIENT": "Data Deficient",
        "EXTINCT": "Extinct", "EXTINCT_IN_THE_WILD": "Extinct in the Wild"}


def _get(url: str, timeout: float = TIMEOUT, **params):
    """GET json; retries politely on HTTP 429 (honours Retry-After, max 5 retries)."""
    for attempt in range(6):
        try:
            r = requests.get(url, params=params or None, headers=HEADERS, timeout=timeout)
            if r.status_code == 429 and attempt < 5:
                time.sleep(min(float(r.headers.get("Retry-After", 2 ** attempt)), 8))
                continue
            r.raise_for_status()
            return r.json()
        except Exception as e:  # network, HTTP, JSON: all mean "source unavailable"
            log.debug("GET %s failed: %s", url, e)
            return None


def known_countries(rows: list[dict]) -> list[dict]:
    """Drops GBIF's "ZZ" (records with no known country), which is not a place to show."""
    return [r for r in rows if r.get("code") != "ZZ"]


def country_name(code: str) -> str:
    c = pycountry.countries.get(alpha_2=code)
    return getattr(c, "common_name", None) or c.name if c else code


def gbif(name: str, rank: str, timeout: float = TIMEOUT) -> dict | None:
    for hint in ({"kingdom": "Animalia", "phylum": "Chordata"}, {"kingdom": "Animalia", "rank": rank.upper()}, {"kingdom": "Animalia"}, {}):  # context hints first
        m = _get(f"{GBIF}/species/match", timeout, name=name, **hint)
        if m and "usageKey" in m and m.get("kingdom") == "Animalia" and (m.get("rank") or "").lower() == rank \
                and m.get("matchType") not in ("HIGHERRANK", "NONE"):
            break
    else:  # match endpoint gave only a higher rank (homonyms such as Diodon): search the backbone for the accepted animal
        r = _get(f"{GBIF}/species", timeout, name=name, rank=rank.upper(), datasetKey=BACKBONE, limit=20)
        hit = next((x for x in (r or {}).get("results", []) if x.get("taxonomicStatus") == "ACCEPTED"
                    and x.get("kingdom") == "Animalia" and x.get("phylum") == "Chordata"), None)
        if not hit:
            return None
        m = {"usageKey": hit["key"], "canonicalName": hit.get("canonicalName"), "order": hit.get("order"),
             "family": hit.get("family"), "class": hit.get("class")}
    key, accepted = m.get("acceptedUsageKey") or m["usageKey"], m.get("canonicalName") or name
    if key != m["usageKey"]:  # synonym: use the accepted taxon
        a = _get(f"{GBIF}/species/{key}", timeout)
        accepted = (a or {}).get("canonicalName") or accepted
    with ThreadPoolExecutor(3) as ex:
        v = ex.submit(_get, f"{GBIF}/species/{key}/vernacularNames", timeout, limit=200)
        o = ex.submit(_get, f"{GBIF}/occurrence/search", timeout, taxonKey=key, limit=0, facet="country", facetLimit=9)
        i = ex.submit(_get, f"{GBIF}/species/{key}/iucnRedListCategory", timeout)
        v, o, i = v.result(), o.result(), i.result()
    eng = [x["vernacularName"].strip() for x in (v or {}).get("results", []) if x.get("language") == "eng"]
    iucn = IUCN.get((i or {}).get("category"))
    return {"key": key, "accepted_name": accepted, "order": m.get("order"), "family": m.get("family"),
            "class": m.get("class"), "common_names": eng,
            "occurrence_count": (o or {}).get("count"),
            "top_countries": known_countries([{"country": country_name(c["name"]), "code": c["name"], "records": c["count"]}
                                              for f in (o or {}).get("facets", []) for c in f.get("counts", [])])[:8],
            "iucn": iucn, "iucn_code": (i or {}).get("code") if iucn else None}


def worms(name: str, timeout: float = TIMEOUT) -> dict | None:
    recs = _get(f"https://www.marinespecies.org/rest/AphiaRecordsByName/{name}", timeout, like="false")
    recs = [x for x in recs if x.get("kingdom") == "Animalia"] if isinstance(recs, list) else []
    if not recs:
        return None
    r = next((x for x in recs if x.get("status") == "accepted"), recs[0])
    flag = lambda k: None if r.get(k) is None else bool(r[k])  # noqa: E731
    return {"aphia_id": r.get("AphiaID"), "marine": flag("isMarine"), "brackish": flag("isBrackish"),
            "freshwater": flag("isFreshwater"), "url": r.get("url"), "class": r.get("class"),
            "order": r.get("order"), "family": r.get("family")}


def wikipedia(title: str, timeout: float = TIMEOUT) -> dict | None:
    """Page summary; {"skipped": title} for a disambiguation page; None if missing."""
    with _WIKI_SLOTS:
        j = _get(f"https://en.wikipedia.org/api/rest_v1/page/summary/{title.replace(' ', '_')}", timeout)
    if not j:
        return None
    if j.get("type") == "disambiguation":
        return {"skipped": j.get("title") or title}
    if j.get("type") != "standard" or not j.get("extract"):
        return None
    return {"title": j.get("title"), "extract": j["extract"],
            "image_url": (j.get("thumbnail") or {}).get("source"),
            "page_url": (j.get("content_urls") or {}).get("desktop", {}).get("page")}
