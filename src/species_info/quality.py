"""Quality report for the taxa of one run (cache_only) and an optional live check of the Wikipedia links."""

import argparse
import logging
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd

from src.species_info import sources
from src.species_info.lookup import get_info

log = logging.getLogger(__name__)
yn = lambda x: "y" if x else "n"  # noqa: E731


def taxa_of(predictions: Path, methods=("cnn_verified", "mmseqs2", "blast")) -> list[tuple[str, str]]:
    df = pd.read_csv(predictions, sep="\t", dtype=str, keep_default_na=False)
    df = df[df["method"].isin(methods) & (df["predicted_taxon"] != "")]
    return sorted(set(zip(df["predicted_taxon"], df["rank"])), key=lambda t: (("species", "genus", "family").index(t[1]), t[0]))


def verify_links(infos: list[dict]) -> list[str]:
    """Stored Wikipedia link vs image_credit_url (must be identical) and vs a fresh lookup of the same page source."""
    bad = []
    def chk(i):
        if i["links"]["wikipedia"] != i["image_credit_url"]:
            return f"{i['name']}: link {i['links']['wikipedia']} != credit {i['image_credit_url']}"
        if i["links"]["wikipedia"]:
            fresh = sources.wikipedia(i["accepted_name"] or i["name"])
            fresh = (fresh or {}).get("page_url")
            if fresh and fresh != i["links"]["wikipedia"]:
                return f"{i['name']}: stored {i['links']['wikipedia']} but a fresh lookup gives {fresh}"
    with ThreadPoolExecutor(4) as ex:
        bad = [b for b in ex.map(chk, infos) if b]
    return bad


def report(predictions: Path, out: Path, check_links: bool = True) -> str:
    infos = [get_info(n, r, mode="cache_only") for n, r in taxa_of(predictions)]
    rows = ["| taxon | rank | accepted name differs | common name | description | photo | habitat (M/B/F) | IUCN | monotypic of | skipped pages |",
            "|---|---|---|---|---|---|---|---|---|---|"]
    h = lambda v: "?" if v is None else ("y" if v else "n")  # noqa: E731  ? = not recorded
    for i in infos:
        hb = i["habitat"]
        rows.append(f"| {i['name']} | {i['rank']} | {yn(i['accepted_name'])}{' (' + i['accepted_name'] + ')' if i['accepted_name'] else ''} "
                    f"| {i['common_name'] or ''} | {yn(i['description'])} | {yn(i['image_url'])} | {h(hb['marine'])}/{h(hb['brackish'])}/{h(hb['freshwater'])} "
                    f"| {i['iucn'] or ''} | {i['monotypic_of'] or ''} | {'; '.join(i['skipped_pages'])} |")
    s = {r: [i for i in infos if i["rank"] == r] for r in ("species", "genus", "family")}
    lines = ["# Species info quality (florida_real taxa)", "",
             "Taxa = every taxon called by our model, MMseqs2 or BLAST on `florida_real`, read from `shared_data/species_cache` "
             "(habitat: y/n, `?` = not recorded).", "", "| rank | taxa | description | photo | common name | habitat recorded | IUCN category | accepted name differs | monotypic |",
             "|---|---|---|---|---|---|---|---|---|"]
    for r, v in s.items():
        lines.append(f"| {r} | {len(v)} | {sum(bool(i['description']) for i in v)} | {sum(bool(i['image_url']) for i in v)} | "
                     f"{sum(bool(i['common_name']) for i in v)} | {sum(i['habitat']['marine'] is not None for i in v)} | "
                     f"{sum(bool(i['iucn']) for i in v)} | {sum(bool(i['accepted_name']) for i in v)} | {sum(bool(i['monotypic_of']) for i in v)} |")
    unavailable = [i["name"] for i in infos if i["data_source"] == "unavailable"]
    lines += ["", f"Taxa with no data at all (GBIF has no match, nothing cached): {', '.join(unavailable) or 'none'}."]
    if check_links:
        bad = verify_links(infos)
        lines += ["", f"Wikipedia link check (stored link = image credit link = fresh lookup): {len(bad)} mismatch(es)."] + [f"- {b}" for b in bad]
    out.write_text("\n".join(lines + ["", "## Per taxon", ""] + rows) + "\n")
    return "\n".join(lines)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--predictions", type=Path, default=Path("shared_data/runs/real_run/predictions.tsv"))
    p.add_argument("--out", type=Path, default=Path("docs/SPECIES_INFO_QUALITY.md"))
    p.add_argument("--no-links", action="store_true")
    a = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    print(report(a.predictions, a.out, not a.no_links))


if __name__ == "__main__":
    main()
