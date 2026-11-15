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

## 2026-11-15 — T12 encoding, CNN, training, classify (Dev A)
- Branch: feat/T12-model (off develop with T10 + T20 merged). Not pushed.
- Files: src/models/{encoding,augment,cnn,train,classify}.py, tests/test_models.py;
  src/utils/device.py (bug fix: `set_seed` called the non-existent `torch.backends.mps.manual_seed`,
  which crashed on Apple Silicon; now `torch.mps.manual_seed`).
- Tests: `uv run pytest` — 71 pass (6 new in tests/test_models.py, ~10 s on CPU).
- Real run (`python -m src.models.train --reference-dir data/reference`, seed 0, 30 epochs max):
  6,346 classes; train 6,763 / val 418 / test 1,486 sequences; early stop after 14 epochs (best val loss
  1.240 at epoch 9); species-level test accuracy 0.7537; training time 159 s on MPS (~11 s/epoch).
- Fixture dev run (31 train seqs, 15 epochs): test accuracy 0.68, 4 s.
- Real ASVs (104, T11) classified at tau 0.7, T=1.0 (uncalibrated): 79 species, 6 genus, 6 family,
  13 unresolved; 4 ASVs <90% identical to the reference are among the lowest-confidence ones.
- Design notes: training uses uint8 index arrays and one-hot on device (spec's float32 `one_hot` is
  used for inference); config.json has extra keys (epochs_run, n_classes, train_time_s, device,
  test_species_accuracy, best_val_loss); for `unresolved` calls `confidence` is the best family probability.
- Open issues: model is overconfident on training-like data (train loss 0.09 vs val loss 1.37), so T13
  calibration matters; val/test come from the same species as train (only 1–2 sequences per species),
  so 75% is accuracy on known species, not novelty detection.
