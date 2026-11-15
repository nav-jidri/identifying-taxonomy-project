import pandas as pd

from src.ingest.to_contract import to_contract


def test_to_contract(tmp_path):
    (tmp_path / "table.tsv").write_text("#OTU ID\tS1\tS2\nasv_000001\t5\t0\nasv_000002\t0\t3\nasv_000003\t0\t0\n")
    (tmp_path / "asv.fasta").write_text(">asv_000001\nacgt\n>asv_000002\nGGCC\n>asv_000003\nTTTT\n")
    (tmp_path / "meta.csv").write_text("sample_id,latitude,longitude,date,depth_m\nS1,28.5,-80.6,2018-06-12,0\n")
    out = tmp_path / "out"
    to_contract(tmp_path / "table.tsv", tmp_path / "asv.fasta", tmp_path / "meta.csv", "test", out)

    t = pd.read_csv(out / "asv_table.tsv", sep="\t")
    assert t.values.tolist() == [["asv_000001", "S1", 5], ["asv_000002", "S2", 3]]  # zeros dropped
    assert (out / "asv.fasta").read_text() == ">asv_000001\nACGT\n>asv_000002\nGGCC\n"  # unused ASV dropped, uppercase
    s = pd.read_csv(out / "samples.tsv", sep="\t", dtype=str, keep_default_na=False)
    assert list(s.columns) == ["sample_id", "latitude", "longitude", "date", "depth_m", "dataset"]
    assert s.loc[s.sample_id == "S2", "latitude"].item() == ""  # missing metadata -> empty
    assert s.loc[s.sample_id == "S1", "date"].item() == "2018-06-12"


def test_min_reads_drops_sample(tmp_path):
    (tmp_path / "table.tsv").write_text("#OTU ID\tS1\tS2\nasv_000001\t500\t3\nasv_000002\t0\t4\n")
    (tmp_path / "asv.fasta").write_text(">asv_000001\nACGT\n>asv_000002\nGGCC\n")
    to_contract(tmp_path / "table.tsv", tmp_path / "asv.fasta", None, "test", tmp_path / "out", min_reads=200)
    assert pd.read_csv(tmp_path / "out" / "samples.tsv", sep="\t")["sample_id"].tolist() == ["S1"]
    assert pd.read_csv(tmp_path / "out" / "asv_table.tsv", sep="\t")["sample_id"].unique().tolist() == ["S1"]
    assert ">asv_000002" not in (tmp_path / "out" / "asv.fasta").read_text()  # ASV only present in dropped sample
