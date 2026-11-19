"""Fill the species-info cache for every taxon in predictions.tsv files (run once online, demo offline)."""

import argparse
import logging
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd

from src.species_info.lookup import CACHE_DIR, cache_path, get_info

log = logging.getLogger(__name__)


def prefill(predictions: list[Path], methods: list[str] | None = None, cache_dir: Path = CACHE_DIR,
            workers: int = 8, only_missing: bool = False) -> dict:
    t0 = time.time()
    df = pd.concat([pd.read_csv(p, sep="\t", dtype=str, keep_default_na=False) for p in predictions])
    if methods:
        df = df[df["method"].isin(methods)]
    df = df[df["predicted_taxon"] != ""]
    taxa = set(zip(df["predicted_taxon"], df["rank"]))
    taxa |= {(n.split()[0], "genus") for n, r in taxa if r == "species"}
    if only_missing:  # skip taxa already cached
        taxa = {t for t in taxa if not cache_path(*t, cache_dir).exists()}
    results: dict = {}

    def run(batch):
        with ThreadPoolExecutor(workers) as ex:
            for key, info in zip(batch, ex.map(lambda k: get_info(*k, mode="live_first", cache_dir=cache_dir), batch)):
                results[key] = info

    run(sorted(taxa))
    fams = {(i["family"], "family") for (n, r), i in results.items() if r == "species" and i.get("family")} - set(results)
    if only_missing:
        fams = {t for t in fams if not cache_path(*t, cache_dir).exists()}
    run(sorted(fams))
    status = {"found": 0, "partial": 0, "failed": 0}
    for (n, r), info in results.items():
        ok = len(info["sources_ok"]) if info["data_source"] == "live" else 0
        status["found" if ok == 3 else "partial" if ok else "failed"] += 1
        if ok < 3:
            log.info("%s (%s): sources ok = %s", n, r, info["sources_ok"] if ok else "none (cache kept if any)")
    return status | {"taxa": len(results), "seconds": round(time.time() - t0, 1)}


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--predictions", type=Path, nargs="+", required=True)
    p.add_argument("--methods", nargs="*")
    p.add_argument("--cache-dir", type=Path, default=CACHE_DIR)
    p.add_argument("--workers", type=int, default=8)
    a = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    print(prefill(a.predictions, a.methods, a.cache_dir, a.workers))


if __name__ == "__main__":
    main()
