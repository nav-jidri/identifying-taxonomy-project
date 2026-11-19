"""get_info(name, rank): taxon facts from GBIF + WoRMS + Wikipedia, cached as JSON in shared_data/species_cache."""

import json
import logging
import os
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

from src.species_info import sources

log = logging.getLogger(__name__)
CACHE_DIR = Path("shared_data/species_cache")
RANKS = ("species", "genus", "family")
EMPTY = {"accepted_name": None, "also_known_as": None, "common_name": None, "common_names": [], "class": None,
         "order": None, "family": None, "habitat": {"marine": None, "brackish": None, "freshwater": None},
         "description": None, "description_source": None, "image_url": None, "image_credit_url": None,
         "top_countries": [], "occurrence_count": None, "iucn": None, "iucn_code": None, "monotypic_of": None,
         "links": {"gbif": None, "worms": None, "wikipedia": None, "fishbase": None},
         "fetched_at": None, "sources_ok": [], "skipped_pages": []}


def cache_path(name: str, rank: str, cache_dir: Path = CACHE_DIR) -> Path:
    return Path(cache_dir) / rank / (re.sub(r"[^A-Za-z0-9]+", "_", name).strip("_") + ".json")


def _dist(a: str, b: str) -> int:
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[-1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def clean_names(names: list[str], wiki_title: str | None = None, scientific: str = "") -> list[str]:
    """Trim, drop case-insensitive and near duplicates (edit distance <= 2); a name equal to the Wikipedia
    title goes first (in the title's spelling), otherwise GBIF order."""
    names = [" ".join(n.split()) for n in names if n and n.strip()]
    if wiki_title:
        t = wiki_title.lower()
        if any(n.lower() == t for n in names):
            names = [wiki_title] + names
    out: list[str] = []
    for n in names:
        if n.lower() != scientific.lower() and all(_dist(n.lower(), o.lower()) > 2 for o in out):
            out.append(n)
    return out


def _binomial(extract: str, genus: str | None = None) -> str | None:
    m = re.search(rf"\b({re.escape(genus) if genus else '[A-Z][a-z]+'} [a-z]{{3,}})\b", extract[:400])
    return m.group(1) if m else None


def _fetch(name: str, rank: str) -> dict:
    with ThreadPoolExecutor(3) as ex:
        fg = ex.submit(sources.gbif, name, rank, sources.TIMEOUT)
        fw = ex.submit(sources.worms, name, sources.TIMEOUT)
        fk = ex.submit(sources.wikipedia, name, sources.TIMEOUT)
        g, w, wiki = fg.result() or {}, fw.result() or {}, fk.result()
    skipped = [wiki["skipped"]] if wiki and "skipped" in wiki else []
    accepted = g.get("accepted_name")
    synonym = bool(accepted) and accepted.lower() != name.lower()
    tries = ([accepted] if synonym else []) + g.get("common_names", [])[:1]
    if synonym or not (wiki and "extract" in wiki):
        for t in tries:
            w2 = sources.wikipedia(t, sources.TIMEOUT)
            if w2 and "skipped" in w2:
                skipped.append(w2["skipped"])
            elif w2 and (t == accepted or name.lower() in w2["extract"].lower()):  # a common-name page must mention the taxon
                wiki = w2
                break
    if wiki and "extract" not in wiki:
        wiki = None
    title = (wiki or {}).get("title")
    monotypic = None
    if wiki and rank != "species" and title and title.lower() != name.lower() and "genus" not in wiki["extract"][:200]:
        monotypic = _binomial(wiki["extract"], name if rank == "genus" else None)
        if rank == "family" and ("family" in wiki["extract"][:200] or title.lower().endswith("ae")):
            monotypic = None  # a family page, not a single species' page
    names = [] if monotypic else clean_names(g.get("common_names", []), title if title and not monotypic else None, name)
    habitat = {k: w.get(k) for k in ("marine", "brackish", "freshwater")}  # None = not recorded
    return {"name": name, "rank": rank, "accepted_name": accepted if synonym else None,
            "also_known_as": name if synonym else None,
            "common_name": names[0] if names else None, "common_names": names[1:6],
            "family": g.get("family") or w.get("family"), "order": g.get("order") or w.get("order"),
            "class": g.get("class") or w.get("class"), "habitat": habitat,
            "description": (wiki or {}).get("extract"), "description_source": "Wikipedia" if wiki else None,
            "image_url": (wiki or {}).get("image_url"), "image_credit_url": (wiki or {}).get("page_url"),
            "top_countries": g.get("top_countries", []), "occurrence_count": g.get("occurrence_count"),
            "iucn": g.get("iucn"), "iucn_code": g.get("iucn_code"), "monotypic_of": monotypic,
            "links": {"gbif": f"https://www.gbif.org/species/{g['key']}" if g.get("key") else None,
                      "worms": w.get("url"), "wikipedia": (wiki or {}).get("page_url"),
                      "fishbase": f"https://www.fishbase.se/summary/{name.replace(' ', '-')}.html" if rank == "species" else None},
            "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "sources_ok": [s for s, d in (("gbif", g), ("worms", w), ("wikipedia", wiki)) if d],
            "skipped_pages": skipped}


def get_info(name: str, rank: str, mode: str | None = None, cache_dir: Path = CACHE_DIR) -> dict:
    """mode "live_first": fetch live (GBIF/WoRMS/Wikipedia in parallel); if GBIF answered, overwrite the cache and
    return data_source "live", else the cached copy ("cache"), else "unavailable". mode "cache_only" never uses the
    network. Default mode: env SPECIES_INFO_MODE, else live_first."""
    if rank not in RANKS:
        raise ValueError(f"rank must be one of {RANKS}")
    mode = mode or os.environ.get("SPECIES_INFO_MODE", "live_first")
    if mode not in ("live_first", "cache_only"):
        raise ValueError("mode must be live_first or cache_only")
    path = cache_path(name, rank, cache_dir)
    if mode == "live_first":
        info = _fetch(name, rank)
        ok = info["sources_ok"]
        cached = json.loads(path.read_text()) if path.exists() else {}
        # GBIF is preferred; WoRMS-only data (taxon missing from GBIF's backbone) is kept unless it would replace a GBIF copy
        if "gbif" in ok or ("worms" in ok and "gbif" not in cached.get("sources_ok", [])):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(info, indent=2, ensure_ascii=False) + "\n")
            return info | {"data_source": "live", "cached_at": None}
        log.warning("no usable live data for %s (%s); falling back to cache", name, rank)
    if path.exists():
        info = copy_empty(name, rank) | json.loads(path.read_text())
        info["image_credit_url"] = info.pop("image_page_url", None) or info["image_credit_url"]  # pre-fix cache files
        info["top_countries"] = sources.known_countries(info["top_countries"])  # cache files saved before "ZZ" was dropped
        return info | {"data_source": "cache", "cached_at": info.get("fetched_at")}
    return copy_empty(name, rank) | {"data_source": "unavailable", "cached_at": None}


def copy_empty(name: str, rank: str) -> dict:
    return json.loads(json.dumps(EMPTY)) | {"name": name, "rank": rank}
