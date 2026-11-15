"""Write split.tsv (train/val/test/heldout) for a reference directory."""

import argparse
import random
from pathlib import Path

import pandas as pd


def make_split(tax: pd.DataFrame, heldout_fraction: float = 0.15, seed: int = 0) -> pd.DataFrame:
    rng = random.Random(seed)
    species = sorted(tax["species"].unique())
    n_per_genus = tax.groupby("genus")["species"].nunique()
    eligible = sorted(tax.loc[tax["genus"].map(n_per_genus) >= 2, "species"].unique())
    heldout = set(rng.sample(eligible, min(round(heldout_fraction * len(species)), len(eligible))))
    split = {}
    for sp, grp in tax.groupby("species"):
        accs = sorted(grp["accession"])
        if sp in heldout:
            labels = ["heldout"] * len(accs)
        else:
            rng.shuffle(accs)
            labels = {1: ["train"], 2: ["test", "train"]}.get(len(accs), ["test", "val"] + ["train"] * (len(accs) - 2))
        split.update(zip(accs, labels))
    return pd.DataFrame({"accession": tax["accession"], "split": tax["accession"].map(split)})


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--reference-dir", type=Path, required=True)
    p.add_argument("--heldout-fraction", type=float, default=0.15)
    p.add_argument("--seed", type=int, default=0)
    a = p.parse_args()
    tax = pd.read_csv(a.reference_dir / "reference_taxonomy.tsv", sep="\t", dtype=str)
    make_split(tax, a.heldout_fraction, a.seed).to_csv(a.reference_dir / "split.tsv", sep="\t", index=False)


if __name__ == "__main__":
    main()
