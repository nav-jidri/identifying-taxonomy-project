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

## Metadata (from NCBI BioSample, no S1 Table needed)

`shared_data/real/` holds the final contract files: 21 samples, 104 ASVs. Coordinates, date and depth come
from the BioSample records (`decimalLatitude/Longitude`, `collection_date` = 2018-06-18, depth 0 m).
sample_id = SRR run id; `sample_map.tsv` maps it to the library name and site.

- The 24 MiFish libraries are 24 separate BioSamples (SAMN21902131-154), not PCR replicates of 12 samples,
  so no libraries were merged. They fall on 7 distinct coordinate sets (6 with 3-4 libraries, 1 singleton),
  while the paper describes 6 sites x 2 replicates; the extra libraries could not be explained from BioSample.
- Site assignment: libraries come in blocks of 4 per site, so `sample_map.tsv` puts MiF7 in the same site
  as MiF6/MiF8/MiF9 (site5, 6 sites in total, matching the paper). MiF7's BioSample coordinates
  (28.9039, -80.824) are about 5 km from that site and look mistyped, but `samples.tsv` keeps the coordinates
  as recorded in BioSample.
- Dropped for < 200 total reads (`--min-reads 200`): MiF8 (25 reads), MiF63 (127), MiF56 (26).
- All samples share one date, so the date carries no information beyond "June 2018".
