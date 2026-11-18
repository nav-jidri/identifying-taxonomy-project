"""get_info(name, rank): taxon facts from GBIF + WoRMS + Wikipedia, cached as JSON in shared_data/species_cache."""

import json
import logging
import re
from datetime import datetime, timezone
from pathlib import Path

from src.species_info import sources

log = logging.getLogger(__name__)
CACHE_DIR = Path("shared_data/species_cache")
RANKS = ("species", "genus", "family")


def cache_path(name: str, rank: str, cache_dir: Path = CACHE_DIR) -> Path:
    return Path(cache_dir) / rank / (re.sub(r"[^A-Za-z0-9]+", "_", name).strip("_") + ".json")


def _fetch(name: str, rank: str) -> dict:
    g, w = sources.gbif(name), sources.worms(name)
    wiki = sources.wikipedia(name)
    if wiki is None:
        for common in (g or {}).get("common_names", [])[:1]:
            wiki = sources.wikipedia(common)
    g, w = g or {}, w or {}
    habitat = {k: w.get(k) for k in ("marine", "brackish", "freshwater")}  # None = not recorded
    links = {"gbif": f"https://www.gbif.org/species/{g['key']}" if g.get("key") else None,
             "worms": w.get("url"), "wikipedia": (wiki or {}).get("page_url"),
             "fishbase": f"https://www.fishbase.se/summary/{name.replace(' ', '-')}.html" if rank == "species" else None}
    return {"name": name, "rank": rank, "common_names": g.get("common_names", []),
            "family": g.get("family") or w.get("family"), "order": g.get("order") or w.get("order"),
            "class": g.get("class") or w.get("class"), "habitat": habitat,
            "description": (wiki or {}).get("extract"), "description_source": "Wikipedia" if wiki else None,
            "image_url": (wiki or {}).get("image_url"), "image_page_url": (wiki or {}).get("page_url"),
            "occurrence_count": g.get("occurrence_count"), "top_countries": g.get("top_countries", []),
            "iucn": g.get("iucn"), "links": links,
            "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "sources_ok": [s for s, d in (("gbif", g), ("worms", w), ("wikipedia", wiki)) if d]}


def get_info(name: str, rank: str, cache_dir: Path = CACHE_DIR) -> dict:
    """Cached lookup; a result where every source failed is returned but never cached."""
    if rank not in RANKS:
        raise ValueError(f"rank must be one of {RANKS}")
    path = cache_path(name, rank, cache_dir)
    if path.exists():
        return json.loads(path.read_text())
    info = _fetch(name, rank)
    if info["sources_ok"]:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(info, indent=2, ensure_ascii=False) + "\n")
    else:
        log.warning("all sources failed for %s (%s); not cached", name, rank)
    return info
