from pathlib import Path

import pandas as pd
import pytest
from Bio import SeqIO

from src.reference.build_reference import (build_from_records, dedup, extract_inserts,
                                           is_binomial, parse_genbank)
from src.reference.split import make_split

FIXTURE = Path(__file__).parent / "fixtures" / "ncbi_sample.gb"


def test_parse_genbank():
    recs = parse_genbank([FIXTURE])
    assert [r["accession"] for r in recs] == [f"AB00000{i}.1" for i in range(1, 5)]
    assert recs[0]["organism"] == "Thunnus albacares" and recs[0]["taxid"] == "8236"


@pytest.mark.parametrize("name,ok", [
    ("Thunnus albacares", True), ("Thunnus sp.", False), ("Thunnus cf. albacares", False),
    ("Thunnus aff. albacares", False), ("Thunnus", False), ("Thunnus sp. 2", False),
    ("Thunnus albacares x Thunnus obesus", False),
])
def test_is_binomial(name, ok):
    assert is_binomial(name) is ok


def test_extract_inserts_both_orientations():
    recs = extract_inserts(parse_genbank([FIXTURE]))
    # AB000004 has no primers -> discarded; AB000002 is reverse-complemented -> still found
    assert [r["accession"] for r in recs] == ["AB000001.1", "AB000002.1", "AB000003.1"]
    assert all(140 <= len(r["seq"]) <= 220 for r in recs)
    assert len(recs[0]["seq"]) == 170 and len(recs[1]["seq"]) == 180


def _r(acc, sp, seq):
    return {"accession": acc, "species": sp, "seq": seq}


def test_dedup_rules():
    kept, amb = dedup([_r("A2", "a b", "AAA"), _r("A1", "a b", "AAA"),   # same species -> keep A1
                       _r("B1", "c d", "CCC"), _r("B2", "e f", "CCC"),   # cross-species -> drop both
                       _r("D1", "g h", "GGG")])
    assert [r["accession"] for r in kept] == ["A1", "D1"]
    assert sorted(r["accession"] for r in amb) == ["B1", "B2"]


def test_build_from_records(tmp_path):
    recs = [{"accession": "A1", "organism": "Thunnus albacares", "taxid": "1", "seq": "ACGT"},
            {"accession": "A2", "organism": "No Family", "taxid": "2", "seq": "GGGG"}]
    lineages = {"1": {"genus": "Thunnus", "family": "Scombridae", "order": "Scombriformes", "class": "Teleostei"},
                "2": {"genus": "No"}}
    log: list[str] = []
    build_from_records(recs, lineages, tmp_path, log)
    tax = pd.read_csv(tmp_path / "reference_taxonomy.tsv", sep="\t")
    assert list(tax.columns) == ["accession", "species", "genus", "family", "order", "class"]
    assert tax["accession"].tolist() == ["A1"]  # record without family dropped
    assert [r.id for r in SeqIO.parse(tmp_path / "reference.fasta", "fasta")] == ["A1"]
    assert (tmp_path / "build_log.txt").read_text().strip()


def _tax():
    rows = []
    for genus, n_species in [("G1", 4), ("G2", 4), ("G3", 1)]:
        for s in range(n_species):
            for k in range(1 + s % 4):  # 1-4 sequences per species
                rows.append((f"{genus}s{s}_{k}", f"{genus} sp{s}", genus))
    return pd.DataFrame(rows, columns=["accession", "species", "genus"])


def test_split_rules():
    tax = _tax()
    sp = make_split(tax, 0.3, seed=0).merge(tax, on="accession")
    assert sp["accession"].is_unique and len(sp) == len(tax)
    held = set(sp.loc[sp["split"] == "heldout", "species"])
    assert held and not (held & set(sp.loc[sp["split"] != "heldout", "species"]))
    assert not any(s.startswith("G3") for s in held)  # single-species genus never held out
    for _, g in sp[~sp["species"].isin(held)].groupby("species"):
        counts = g["split"].value_counts().to_dict()
        n = len(g)
        assert counts.get("test", 0) == (1 if n >= 2 else 0)
        assert counts.get("val", 0) == (1 if n >= 3 else 0)
        assert counts.get("train", 0) == max(1, n - 2) if n >= 3 else counts.get("train", 0) == 1


def test_split_reproducible():
    tax = _tax()
    assert make_split(tax, 0.3, seed=5).equals(make_split(tax, 0.3, seed=5))
