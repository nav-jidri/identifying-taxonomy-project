
## 2026-11-15 — T11 real eDNA → ASVs (Dev A)
- Branch: feat/T11-ingest
- Dataset: Kumar et al. 2022 (PLoS ONE 17(6): e0266720), BioProject PRJNA767409, MiFish-U libraries (MiF*) only.
- Files: src/ingest/{download_sra.sh,make_asv.sh,to_contract.py,README.md}, tests/test_ingest.py,
  shared_data/real/{asv.fasta,asv_table.tsv,samples.tsv,sample_map.tsv}
- Tests: `uv run pytest tests/test_ingest.py` — 2 pass.
- Numbers: 24 libraries (107 MB fastq), primer detection 87–100% per library; 104 ASVs (164–189 bp);
  87/104 ASVs match the T10 reference at >=97% identity (66 at >=99%), 4 below 90%. 21 samples kept
  (3 dropped for < 200 reads). 774 rows in asv_table.tsv.
- Pipeline bugs found on the 3-run dev check: cutadapt needs `--times 2`; vsearch merge needs
  `--fastq_allowmergestagger`; sample names need `--sample` (see src/ingest/README.md).
- Open issues: 7 coordinate sets vs 6 sites in the paper; Dryad ASV table DOI in the paper returns 404;
  exact day-level dates only from BioSample (all 2018-06-18). Not checked: primer sequences against
  Miya et al. 2015.
