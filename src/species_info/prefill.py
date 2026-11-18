"""Fill the species-info cache for every taxon in a predictions.tsv (run once online, demo offline)."""

import argparse
import logging
from pathlib import Path

import pandas as pd

from src.species_info.lookup import CACHE_DIR, get_info

log = logging.getLogger(__name__)


def prefill(predictions: list[Path], methods: list[str] | None = None, cache_dir: Path = CACHE_DIR) -> dict:
    df = pd.concat([pd.read_csv(p, sep="\t", dtype=str, keep_default_na=False) for p in predictions])
    if methods:
        df = df[df["method"].isin(methods)]
    df = df[df["predicted_taxon"] != ""]
    taxa = {(t, r) for t, r in zip(df["predicted_taxon"], df["rank"])}
    status = {"found": 0, "partial": 0, "failed": 0}
    done = set()
    for name, rank in sorted(taxa, key=lambda x: ("species", "genus", "family").index(x[1])):
        todo = [(name, rank)]
        if rank == "species":
            todo.append((name.split()[0], "genus"))
        for n, r in todo:
            if (n, r) in done:
                continue
            done.add((n, r))
            info = get_info(n, r, cache_dir)
            if rank == "species" and r == "species" and info.get("family"):
                todo.append((info["family"], "family"))
            ok = len(info["sources_ok"])
            status["found" if ok == 3 else "partial" if ok else "failed"] += 1
            if not ok or ok < 3:
                log.info("%s (%s): sources ok = %s", n, r, info["sources_ok"])
    return status | {"taxa": len(done)}


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--predictions", type=Path, nargs="+", required=True)
    p.add_argument("--methods", nargs="*")
    p.add_argument("--cache-dir", type=Path, default=CACHE_DIR)
    a = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    print(prefill(a.predictions, a.methods, a.cache_dir))


if __name__ == "__main__":
    main()
