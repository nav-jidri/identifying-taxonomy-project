# src/ingest — real eDNA → contract sample set

Dataset: Kumar et al. 2022, PLoS ONE 17(6): e0266720, BioProject PRJNA767409 (Indian River Lagoon, FL).
The project mixes five primer sets; **only the `MiF*` libraries are MiFish-U** (24 libraries, ~135 MB).

```bash
# 1. run list: MiFish libraries only (SRA Run Selector / efetch runinfo, LibraryName starts with "MiF")
# 2. download (dev run: first 50k read pairs of each run)
src/ingest/download_sra.sh data/real/runs.txt data/real/fastq [MAX_READS]
# 3. reads -> ASVs (fastp -> cutadapt -> vsearch); stops if < 50% of pairs contain the primers
uv run bash src/ingest/make_asv.sh data/real/fastq data/real/asv
# 4. to contract files (metadata CSV: sample_id,latitude,longitude,date,depth_m; sample_id = SRR id)
uv run python -m src.ingest.to_contract --table data/real/asv/table.tsv \
    --asv-fasta data/real/asv/asv.fasta --metadata data/real/metadata.csv \
    --dataset kumar2022 --out-dir shared_data/real
```

Tools: fastp 1.4.0, cutadapt 5.2, vsearch 2.32.0, sratoolkit 3.4.1 (macOS arm64).

## Lessons from the 3-run dev check (MAX_READS=50000)

- cutadapt removes only **one** adapter per read by default. Runs with longer reads (2x218) read through
  the amplicon, so the 3' adapter was trimmed instead of the 5' primer. `--times 2` fixes it.
- Trimmed pairs overlap past each other's ends, so `vsearch --fastq_mergepairs` needs
  `--fastq_allowmergestagger` (otherwise only ~3% of pairs merge).
- vsearch reads the sample name from `;sample=` in the header (`--sample`), not from the label prefix.
- Result after the fixes: 100% primer detection in all 3 runs, 51 ASVs, 168–180 bp, no primer left in any ASV.

Sample-to-site mapping (library name → site, coordinates, date) comes from the paper's S1 Table.
Only "June 2018" is stated in the paper text; day-level dates, if wanted, must come from GEOME/BioSample.
