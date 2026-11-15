# Development log

## 2026-11-14 — T10 reference database (Dev A)
- Branch: feat/T10-reference
- Files: src/reference/build_reference.py, src/reference/split.py, tests/test_reference.py,
  tests/fixtures/ncbi_sample.gb, shared_data/reference/{reference.fasta,reference_taxonomy.tsv,split.tsv}
- Tests: `uv run pytest` — 13 offline tests pass.
- Numbers: NCBI matched 62,633 records; 62,359 parsed (CON records without sequence skipped); 58,301 binomial
  names; 30,797 MiFish-U inserts (140–220 bp); 30,768 with genus+family; 7,562 dropped as identical across
  species; 10,160 kept = 7,466 species, 2,868 genera, 512 families. Split: train 6,763 / val 418 /
  test 1,486 / heldout 1,493 (1,120 species). Download took several attempts (see issues).
- Open issues: 562 rows have empty `order` (NCBI has none for some families). Class names are NCBI's
  (Actinopteri, Chondrichthyes, Cladistia), not "Actinopterygii". NCBI truncates large efetch responses:
  the downloader retries, has a 60 s timeout and falls back to batches of 25. Not checked: whether the
  reference includes many non-marine species.
