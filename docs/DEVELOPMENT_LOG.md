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
- Open issues: 7 coordinate sets vs 6 sites in the paper (MiF7 assigned to site5 in sample_map.tsv, coordinates kept as recorded); Dryad ASV table DOI in the paper returns 404;
  exact day-level dates only from BioSample (all 2018-06-18). Not checked: primer sequences against
  Miya et al. 2015.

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

## 2026-11-15 — T13 calibration + tau (Dev A)
- Branch: feat/T13-calibration (off develop). Reviewed and approved with the tau objective change.
- Files: src/models/calibrate.py (new), src/models/retune_tau.py (new), src/models/train.py (calibration at the end of train()),
  tests/test_calibrate.py (new), tests/test_models.py (temperature.json/config.json assertions).
- Tests: `uv run pytest` — 78 pass.
- Real run (same seed as T12, retrained; accuracy reproduces exactly: 0.7537, 14 epochs, 160 s on MPS):
  T = 1.242. Val (fit set) ECE 0.0596 -> 0.0433, NLL 1.2396 -> 1.1810. Test (held out from fitting)
  ECE 0.0627 -> 0.0347, NLL 1.2980 -> 1.2273.
- tau: swept 0.30..0.95 (step 0.05) on val (418) + a seeded half of the held-out species (560 of 1,120,
  759 sequences; names in config.json `tau_heldout_species`, the other half is untouched for evaluation).
  The first objective (accuracy on assigned - held-out wrongly assigned) only rewarded strictness and chose
  the sweep edge 0.95 (known coverage 26.6%), so it was replaced after review by a balanced score:
  0.5 * (known_correct + heldout_rejected), known_correct = share of val correctly called at species,
  heldout_rejected = share of held-out NOT called at species. Recomputed from the saved model with
  `python -m src.models.retune_tau` (no retraining): **tau = 0.75** (score 0.692; 0.70 -> 0.686,
  0.80 -> 0.688, 0.95 -> 0.617). At 0.75: known correct 56.0% (coverage 59.1%, accuracy of assigned 94.7%),
  held-out refused 82.3%, i.e. 17.7% of truly novel species are still confidently named as a known species
  (limit of thresholding alone; motivation for T30 clustering).
- Real ASVs (104) at tau 0.75: 68 assigned (species), 19 low_confidence (11 genus, 8 family), 17 unresolved.
- Open issues: 17.7% of held-out (novel) species are still named as a known species at tau 0.75; the full
  sweep table is in config.json.

## 2026-11-15 — T30 novelty clustering (Dev A)
- Branch: feat/T30-novelty (off develop with T13 merged). Code approved; benchmark added before merge.
- Files: src/uncertainty/novelty.py, src/uncertainty/benchmark.py, tests/test_novelty.py, tests/test_benchmark.py.
- Tests: 5 new (novelty 3, benchmark 2), 83 pass in total (novelty tests ~30 s, mostly UMAP/numba compile).
- Method: CNN embeddings (256-d) of ASVs with status low_confidence/unresolved -> UMAP(10-d, n_neighbors 15,
  min_dist 0, seed 0) -> sklearn HDBSCAN(min_cluster_size, default 3, CLI --min-cluster-size); 2-d UMAP in novelty_umap.tsv. < 10 uncertain
  ASVs: no clustering. Added optional args beyond the interface: `evaluate_novelty(..., probabilities,
  exclude_species, out_path)`; CLI flags --truth, --probabilities, --exclude-tau-heldout.
- Mock run (data/mock, real reference, tau 0.75): 235 ASVs, 117 uncertain -> 9 clusters, 27 noise.
- Novelty metrics use only held-out species NOT in config.json tau_heldout_species (untouched half):
  23 of the 34 held-out mock ASVs (23 species; 11 ASVs from the tuning half excluded), plus 201 known ASVs.
  novelty recall 0.870 (20/23 not assigned at species), AUROC (1 - max species prob) 0.786,
  known ASVs flagged not-species-assigned 0.438, ARI 0.0 on 13 clustered novel ASVs.
- Cluster composition (evaluation set, 108 uncertain ASVs, 20 novel = 18.5%): no cluster is mostly novel
  (best: 5/18 novel); 7 novel ASVs are noise, 13 sit in clusters mixed with known low-confidence ASVs.
- Default min_cluster_size changed from 5 to 3 after the benchmark (chore/board-and-defaults): less noise
  (16.3% vs 24.9%) and higher ARI vs genus (0.402 vs 0.271) and vs species (0.292 vs 0.189).
- Mock result is NOT a fair clustering test (one ASV per novel species + min_cluster_size 5): kept for the record.
  ARI 0.0 was guaranteed; clusters mostly group known-but-uncertain ASVs.
- Novelty benchmark on the reference itself (`python -m src.uncertainty.benchmark --reference-dir data/reference
  --out-dir data/runs/novelty_benchmark`, seed 0, tau 0.75): novel = 734 held-out sequences of the 560 untouched
  held-out species (never used for tau); known = 734 random split==test sequences.
  - novelty recall 0.824; known flagged not-species-assigned 0.396; AUROC (1 - max species prob) 0.791.
  - novel sequences called at: species 17.6% (129), genus 18.8% (138), family 24.1% (177), unresolved 39.5%.
    Placement: genus calls in the correct genus 93.5% (n=138); family calls in the correct family 98.3%
    (n=177); even the confidently misnamed species calls land in the correct genus 93.8% (n=129).
  - clustering of the 896 uncertain ASVs (605 novel = 67.5% base rate):
    min_cluster_size 5: 62 clusters, noise 24.9%, median purity 0.70, 47 clusters >50% novel,
    ARI vs species 0.189, vs genus 0.271 (458 clustered novel).
    min_cluster_size 3: 122 clusters, noise 16.3%, median purity 0.67, 90 clusters >50% novel,
    ARI vs species 0.292, vs genus 0.402 (521 clustered novel).
  - Reading: the uncertainty signal and genus/family placement work; clusters follow genus structure
    (ARI genus > ARI species) but their novel-share is about the base rate, so a cluster is evidence of a
    shared lineage, not proof of novelty. Species-level ARI has a low ceiling (about 1.3 sequences per species).
- Open issues: mock communities need several ASVs per novel species to test clustering; known sequences are
  often below tau (about 40% flagged), which dilutes the novelty signal.

## 2026-11-15 — Soft richness fix (spec change, agreed with Dev B)
- Branch: fix/soft-richness (off develop with T21 / PR #4 merged).
- Why: the rule "taxa with E[n_j] >= 1 count toward richness" depends on read depth (a species with probability
  1/25,000 counts in a 25,000-read sample): soft richness was 84–356 (median 210) against 13–34 hard on the real
  sample set, and 528 vs 23.5 truth on the mock.
- Change: soft richness = expected richness = sum_j [1 - prod_i (1 - P(j|x_i))] over the ASVs of the sample
  (log1p; assumes independent ASVs). Float for mode=soft, integer for hard. Shannon and Simpson in soft mode
  still use E[n_j]. Files: src/diversity/metrics.py, tests/test_diversity.py (hand example 1.88; read-depth
  independence; fully confident model -> soft == hard), AI_CONTEXT.md sections 2 and 5.
- Tests: 103 pass.
- Validation on data/mock (10 samples, CNN at tau 0.75; error = CNN - truth):
  | | richness MAE / bias | Shannon MAE / bias | Simpson MAE / bias |
  | CNN hard | 11.70 / -11.70 | 0.662 / -0.662 | 0.104 / -0.104 |
  | CNN soft (new) | 0.27 / -0.27 | 1.372 / +1.372 | 0.052 / +0.052 |
  | CNN soft (old E>=1) | 504.6 / +504.6 | – | – |
  Mean per sample: truth richness 23.5, hard 11.8, soft 23.2; truth Shannon 2.47, hard 1.81, soft 3.84.
- Real sample set (21 samples, tau 0.75): hard richness median 24 (13–34), soft median 33.5 (17.7–47.8),
  ASVs per sample median 38; soft <= ASV count everywhere. Mean Shannon hard 1.46, soft 2.05.
- Open issues: (1) soft Shannon overestimates truth by 1.37 nats on the mock (worse than hard, -0.66):
  the tails of the probability distribution add many tiny taxa; Simpson is fine. (2) The mock has one ASV per
  species, so soft richness ~ number of ASVs is partly a property of the mock; real data (several ASVs per
  species) was not validated against truth. (3) probabilities.parquet drops prob < 1e-4, so soft richness is a
  slight underestimate.

## 2026-11-15 — Mock realism: several ASVs per species (cross-dev, agreed with Dev B)
- Branch: feat/mock-multi-asv. Files: src/simulate/mock_community.py (`--asvs-per-species MIN MAX`,
  `asvs_per_species=(MIN, MAX)`), tests/test_simulate.py (3 new tests).
- With k > 1 every ASV is a distinct variant (1–3 substitutions) of one of the species' test/heldout sequences;
  the species' reads are split 1 + multinomial(Dirichlet). Default (1, 1) is byte-identical to the previous
  output for the same arguments (checked against the original code); truth.tsv keeps one row per ASV and
  diversity_truth.tsv stays per species.
- data/mock regenerated with `--asvs-per-species 1 3 --seed 0` on data/reference: 10 samples, 617 ASVs,
  307 (sample, species) pairs with 1/2/3 ASVs = 101/102/104; 90 ASVs from 47 held-out (novel) species.

## 2026-11-15 — Soft Shannon/Simpson as Monte Carlo expected diversity (cross-dev, agreed with Dev B)
- Branch: fix/soft-mc. Files: src/diversity/metrics.py, tests/test_diversity.py, AI_CONTEXT.md (section 2).
- Why: Shannon of the expected counts E[n_j] is not the expected Shannon; spreading each ASV's reads over its
  probability tail rewards uncertainty (bias +1.37 nats on the old mock).
- Change: soft Shannon and Simpson = mean over 200 seeded draws (`seed`, `n_draws` arguments / `--seed`,
  `--n-draws`; defaults 0 and 200) in which every ASV is assigned wholly to one species sampled from its
  renormalised P(j|x_i); read counts, numpy-vectorised. Soft richness stays the analytic expected richness
  (uses the stored, un-renormalised probabilities; probabilities < 1e-4 are not stored, so values are very slightly
  low). `expected_count_diversity()` keeps the old E[n_j] Shannon/Simpson for comparison only.
- Tests: 107 pass. Hand case (2 ASVs) checked against exact enumeration of the 4 joint assignments
  (Shannon 0.5601, Simpson 0.3911; MC with 50k draws within 0.01; E[n_j] Shannon would be 0.970); confident
  model -> soft == hard for all three; seeded = reproducible, different seed differs, richness is seed-free.
- Validation on the regenerated multi-ASV mock (data/mock, `--asvs-per-species 1 3`: 617 ASVs, 10 samples, 61.7
  ASVs and 30.7 true species per sample), CNN at tau 0.75, error = CNN - truth:
  | | richness MAE / bias | Shannon MAE / bias | Simpson MAE / bias |
  | CNN hard | 15.30 / -15.30 | 0.682 / -0.682 | 0.076 / -0.076 |
  | CNN soft MC (new) | 14.08 / +14.08 | 0.247 / +0.247 | 0.013 / +0.013 |
  | CNN soft E[n_j] (old) | – | 1.564 / +1.564 | 0.038 / +0.038 |
  MC seeds 0-4 (200 draws): Shannon MAE 0.247-0.250, Simpson MAE 0.013. MC Shannon MAE beats both alternatives.
  Per-sample means: truth richness 30.7, Shannon 2.85, Simpson 0.924; hard 15.4 / 2.17 / 0.849; soft MC 44.8 / 3.10 / 0.937.
- Real sample set (21 samples, medians): hard richness 24.0, Shannon 1.387, Simpson 0.544; soft MC 33.5, 1.587,
  0.593; old E[n_j] Shannon 1.876, Simpson 0.613 (ASVs per sample median 38).
- Open issue (soft richness): on the multi-ASV mock the analytic expected richness overestimates truth by +14.1
  (44.8 vs 30.7; hard -15.3). 25.1 of the 44.8 come from taxa that are the top-1 call of some ASV, 19.7 from
  tail-only taxa (34% of ASVs have max probability < 0.5). The old 1-ASV-per-species mock hid this (MAE 0.27).
  Independence between ASVs (variants of one species counted as separate draws) and the model's uncertainty
  on mutated variants / novel species both inflate it; it is the same quantity the MC would average.
- Decision (diversity frozen after this entry): hard and soft are reported as a lower and an upper bound, not as two
  competing estimates. Bracket check on data/mock (10 samples, CNN at tau 0.75, soft MC seed 0, 200 draws):
  hard <= truth <= soft holds in 10/10 samples for richness, Shannon and Simpson (also 10/10 each side separately).
  Richness: truth mean 30.7, hard 15.4, soft 44.8; truth sits at 0.51 of the way from hard to soft (bracket
  width 29.4). Shannon: truth 2.85, hard 2.17, soft 3.10. Simpson: truth 0.924, hard 0.849, soft 0.937.
- Diagnostic only (not a mode, no contract change): "assign every ASV to its top-1 species" richness per sample
  has MAE 4.20 and bias +4.20 (mean 34.9 vs truth 30.7), closer to truth than soft (+14.1) or hard (-15.3).
- Contract: `compute_diversity` gains optional `seed: int = 0` and `n_draws: int = 200` (AI_CONTEXT.md section 6),
  backward compatible.

## 2026-11-15 — T24 evaluation metrics (Dev A, taken over from Dev B, agreed)
- Branch: feat/T24-evaluation (off develop). Task board: T24 moved to Dev A.
- Files: src/evaluation/metrics.py, tests/test_evaluation.py.
- Tests: 6 new, all pass. Hand-made 6-ASV example (known accuracy 0.25 / 0.75 / 0.75 at species / genus / family;
  novel 0 / 0.5 / 0.5; all 1/6, 4/6, 4/6; a genus call counts at genus and family, not at species; macro
  precision 0.125, recall 0.25, F1 1/6 for known species), ECE of calibrated toy data = 0, missing prediction =
  no call, several methods, ECE only for cnn / species / known.
- Interface: `evaluate(predictions, truth, reference_taxonomy, out_path, probabilities=None)`; the optional
  `probabilities.parquet` switches the ECE row from "species-rank calls only" (confidence = species probability)
  to "all known ASVs, top species probability vs top species correct" (model calibration independent of tau).
  CLI: --predictions --truth --reference-taxonomy --out [--probabilities].
- Real run on the multi-ASV mock (data/mock: 617 ASVs = 527 known + 90 novel), calibrated CNN at tau 0.75:
  | rank | known acc / P / R / F1 | novel acc / P / R / F1 | all acc |
  | species | 0.433 / 0.521 / 0.454 / 0.475 | 0.000 (any species call is wrong) | 0.370 |
  | genus | 0.594 / 0.733 / 0.632 / 0.663 | 0.400 / 0.468 / 0.397 / 0.421 | 0.566 |
  | family | 0.797 / 0.885 / 0.775 / 0.810 | 0.611 / 0.657 / 0.570 / 0.597 | 0.770 |
  Unassigned ASVs count as no call (wrong), so species accuracy ~ coverage x accuracy of assigned calls.
  ECE (cnn, species, known): 0.0271 over species-rank calls only; 0.0817 over all known ASVs (top species
  probability). 23.3% of the 90 novel ASVs are wrongly assigned at species level (reference benchmark: 17.6%).
- Open issues: mock ASVs carry 0-3 substitutions so the all-ASV ECE (0.082) is above the validation-set value
  (0.035); evaluation imports `ece` from src.models.calibrate (pulls in torch).

## 2026-11-15 — T30 re-run on the multi-ASV mock + real-data pipeline run (Dev A)
- Branch: chore/results-dev-a. No code changes. Runs in data/runs/mock_final (not committed) and data/runs/real_final.
- Mock (data/mock, `--asvs-per-species 1 3`, 617 ASVs): classify at config tau 0.75, cluster_unresolved (default
  min_cluster_size 3) on all 350 uncertain ASVs -> 54 clusters, 43 noise. Metrics exclude the 29 ASVs of the
  held-out species used for tau tuning: 61 novel ASVs (29 species) + 527 known; 332 uncertain ASVs, 51 novel (15.4%).
  novelty recall 0.836, AUROC 0.693, known ASVs flagged not-species-assigned 0.533, noise share 0.124,
  purity median 0.0 (5 of 54 clusters > 50% novel; 17 clusters contain a novel ASV, mean purity 0.44),
  ARI 0.726 vs species (= vs genus: the 21 clustered novel species sit in 21 different genera; 42 clustered novel ASVs).
  Reference benchmark (mcs 3): recall 0.824, AUROC 0.791, purity median 0.67, 90 of 122 clusters > 50% novel,
  ARI 0.292 species / 0.402 genus, base rate of novel among uncertain 67.5% (mock: 15.4%, so purity is not comparable).
  Reading: mock clusters group variants of one species (median share of the commonest species per cluster 0.67),
  hence the high ARI, but novel ASVs are not enriched in clusters (14.4% of clustered ASVs vs 15.4% base rate).
- Real sample set (shared_data/real, 21 samples, 104 ASVs), tau 0.75: 68 assigned (species), 19 low_confidence
  (11 genus, 8 family), 17 unresolved; 36 uncertain ASVs -> 4 clusters (30 ASVs) + 6 noise. Per-sample ASVs by
  status (min / median / max): assigned 13 / 25 / 38, low_confidence 2 / 5 / 9, unresolved 3 / 6 / 10; median share
  of reads in assigned ASVs 0.93. Diversity medians over samples: hard richness 24.0, Shannon 1.387, Simpson 0.544;
  soft richness 33.5, Shannon 1.587, Simpson 0.593.

## 2026-11-17 — CNN robustness code (branch feat/cnn-robustness, not merged, no retraining yet)
- Files: src/models/{augment,train,calibrate,classify,retune_tau}.py, tests/test_models.py. Dev B directories untouched.
- Max substitution rate is now a parameter (default 0.03, was 0.01; `train(max_sub_rate=)`, saved in config.json). Indels unchanged.
- tau_genus and tau_family: sweep 0.30..0.95 on val + the held-out tuning half, accuracy at that rank (wrong or no
  call = wrong), tau_genus first, ties to the lowest value; saved with their sweeps in config.json. `classify` reads
  them from config.json and falls back to tau (old models behave as before). `retune_tau` now tunes all three.
- tau_genus / tau_family sweep spans 0.10..0.95 (the v2 variant landed on the old 0.30 floor); species tau sweep unchanged (0.30..0.95).
- Sweep score at genus/family rank: (correct calls - wrong calls) / n, no call = 0, ties to the lowest tau (a first
  version scored plain accuracy, which always picked 0.30). Sweep tables carry tau, coverage, correct, wrong, accuracy, score.
- `train(aug_calibration=True)`: temperature fitted on 5 augmented copies of each val sequence (default off); tau,
  tau_genus, tau_family still chosen on clean val + held-out tuning sequences.
- Tests: full suite 146 passed (5 new). Validation mock for model decisions: data/mock_val (seed 1, 525 ASVs, 10 samples, not committed).
## 2026-11-17 — T40-run reference-completeness experiment (branch chore/t40-run)
- Command: completeness --reference-dir data/reference --mock-dir data/mock --reps 3 --fractions 0 0.2 0.4 0.6 --epochs 30, 12 runs, about 2-3 min each on MPS; each run trains its own CNN (tau from its own config), rebuilds MMseqs2/BLAST databases. Output data/runs/completeness/results.tsv (372 rows). Backup of the full model: data/reference/model_backup_tau075.
- Species / genus accuracy on all mock ASVs (mean over 3 reps; sd <= 0.04): CNN species 0.401 / 0.381 / 0.300 / 0.194 and genus 0.595 / 0.558 / 0.457 / 0.322 at 0 / 20 / 40 / 60% removed; MMseqs2 species 0.331 / 0.272 / 0.212 / 0.136, genus 0.789 / 0.682 / 0.557 / 0.432; BLAST 0.339 / 0.279 / 0.217 / 0.139, genus 0.796 / 0.687 / 0.561 / 0.430.
- Richness / Shannon absolute error vs truth: hard CNN 14.7 / 0.68 -> 21.3 / 1.16; hard MMseqs2 16.4 / 0.81 -> 24.2 / 1.62; soft CNN richness 14.0 -> 16.0, soft Shannon 0.25 -> 0.26 (flat).
- Figures: data/runs/figures/ (five PNGs; mock_run for accuracy, diversity, UMAP; data/reference model for reliability).
- Note: CNN species accuracy at 0% is 0.401 (mean of 3 seeds) vs 0.370 for the single model used in mock_run.

## 2026-11-17 — Model v2 adopted, completeness v2, results (branches feat/cnn-robustness, fix/figures, chore/results-v2)
- v2 = substitution rate 0.03 + tau_genus/tau_family (sweep 0.10-0.95, correct-minus-wrong score); final model in data/reference_v2 (seed 0): tau 0.75, tau_genus 0.30, tau_family 0.30, T 1.043, clean test accuracy 0.7638. data/reference/model (v1) untouched; v1 outputs kept as *_v1 under data/runs.
- data/mock (final test, 617 ASVs), CNN v1 -> v2 (all): species 0.370 -> 0.389, genus 0.566 -> 0.828, family 0.770 -> 0.951; novel wrongly named 23.3% -> 28.9% (21 -> 26 of 90); unresolved 138 -> 21; all-known ECE 0.082 -> 0.107.
- Completeness v2 (3 reps): CNN species 0.418 / 0.392 / 0.301 / 0.212 and genus 0.802 / 0.713 / 0.608 / 0.468 at 0 / 20 / 40 / 60% removed; soft Shannon error 0.23-0.26 (flat).
- Real data (v2): 68 species / 29 genus / 2 family / 5 unresolved; hard CNN Shannon median 2.315 (v1 1.387; MMseqs2/BLAST 1.376) because asv_000001 (302,631 reads) is now a genus call; soft 1.595. One new species disagreement (asv_000032).
- Figures: scripts/figures fixed (PR #27) and regenerated in data/runs/figures.

## 2026-11-18 — cnn_verified (branch feat/verified-species, not merged)
- src/models/verify.py: a CNN species call is kept only if the ASV aligns (BLASTn megablast against the train+val database, max_target_seqs 1000, coverage >= 0.9) to a reference sequence of that species with identity >= id_min; otherwise genus/family fallback with tau_genus / tau_family. `classify.py` now exposes `cnn_probabilities` (predictions unchanged, checked identical on mock_val). `cnn_verified` added to the allowed methods in AI_CONTEXT.md.
- id_min chosen on data/mock_val from {0.97 ... 0.99} by 0.5 * (known correct at species + novel not named at species): 0.97 (score 0.637; 0.975 0.628, 0.98 0.595, 0.985 0.556, 0.99 0.514); saved as verify_identity in data/reference_v2/model/config.json (local; the copy in shared_data/models/v2 does not have it).
- mock_val, all ASVs: cnn species 0.309, cnn_verified 0.293; novel named at species 12.2% -> 7.3% (10 -> 6 of 82); genus/family unchanged.
- cnn_verified follow-up (same branch): id_min sweep extended to 0.93-0.99 on mock_val -> 0.97 again (0.6372; 0.95 0.6368), saved in data/reference_v2 and shared_data/models/v2 config.json. Final mock: novel named as known species cnn 28.9% (26) -> cnn_verified 18.9% (17), mmseqs2/blast 7.8% (7); species all 0.389 -> 0.355. Pipeline accepts method cnn_verified (src/pipeline/run.py; "cnn_verified" added to the allowed methods of src/diversity/metrics.py, which only warned before). Real data: 68 -> 64 species calls, 4 downgraded (asv_000032, 052, 071, 080). shared_data/runs refreshed.

## 2026-11-19 — F1 species info lookup
- Branch: feat/species-info. New: src/species_info/{sources,lookup,prefill}.py, tests/test_species_info.py, shared_data/species_cache/ (244 JSON files, ~1 MB).
- Live smoke test (Mugil curema, Gobiosoma, Ariidae): GBIF v1 match, vernacularNames, iucnRedListCategory, occurrence facet; WoRMS AphiaRecordsByName; Wikipedia REST summary all returned 200. Adaptations: GBIF `class` is null for fishes, so class comes from WoRMS; WoRMS may return several records (accepted one is used); vernacular names filtered to English; GBIF IUCN "NOT_EVALUATED" stored as null.
- Prefill on real_run + mock_run (cnn_verified, mmseqs2, blast): 97 species, 87 genus, 60 family. All three sources: 36/51/33; partial: 61/36/27; none failed. Most partial results lack a Wikipedia page.
- Tests: full suite run before merge. Open issue: a monotypic genus resolves to its species' Wikipedia page, so genus descriptions can repeat the species text.

## 2026-11-19 — F2 species-info fixes, service layer, API snapshot
- Branch: feat/api-service. Changed: src/species_info/{sources,lookup,prefill,quality}.py, new src/api/{service,export}.py, docs/API_CONTRACT.md, docs/SPECIES_INFO_QUALITY.md, tests/test_species_info.py, tests/test_api_service.py, shared_data/species_cache (629+ files, 2.5 MB), shared_data/api_snapshot (187 files, 1.1 MB), pyproject/uv.lock (pycountry).
- Species info: deduped common names, ISO country names, readable IUCN text, accepted-name/also_known_as, disambiguation skip, monotypic_of, live_first/cache_only modes (env SPECIES_INFO_MODE), parallel prefill (8 threads). Wikipedia needs a 2-slot limit (429s otherwise); full prefill 632 taxa took 51 min. 423 taxa have all three sources.
- Link check of the first cache (before the fixes): 116 of 244 links were missing or differed from a fresh lookup (e.g. Cyprinidae pointed to "Animal" via a common-name fallback; now rejected unless the page mentions the taxon). Acropomatidae itself was correct in the file; the earlier F1 report quoted it wrongly.
- Tests: full suite 170 passed. Open issues: monotypic genera are only detected when the page text names a species of that genus (Leiostomus still shows "spot"); 3 taxa not in GBIF backbone (Alpinocottus, Alpinocottus poecilopus, Inu saikaiensis) have no data.

## 2026-11-19 — API fixes found while connecting the frontend
- Branch: feat/api-server (not committed). Changed: src/species_info/{sources,lookup}.py, tests/test_species_info.py, tests/test_api_server.py, pyproject.toml/uv.lock (dev: httpx).
- GBIF's "ZZ" (records with no known country) no longer appears in top_countries: dropped in sources.gbif (facetLimit 9, keeps 8) and when reading cache files saved before the fix, so the 204 cached files that contain it need no rewrite.
- tests/test_api_server.py could not be collected (starlette TestClient needs httpx); httpx added as a dev dependency. Its expected Mugil genus reads were stale (302,631 = asv_000001 alone); with cnn_verified a second Mugil ASV is also a genus call, giving 305,133 from shared_data/runs/real_run.
- End-to-end check with the React frontend (VITE_API_URL=http://localhost:8000, port 3000): uploading the Florida FASTA + counts + samples ran the full pipeline in ~26 s and reproduced florida_real exactly (46 species, 25 genus/family, 12 unknown groups, 21 samples, MMseqs2 agreement 59/59); species pages fetched live (spot: 168,428 GBIF records).
- Tests: full suite 188 passed. Open issue: CORS allows only localhost:3000 and :5173.

## 2026-11-19 — Repo layout: frontend in the repo
- Branch: chore/repo-layout (after PR #35, feat/api-server, was merged into develop). New: frontend/ (React + TypeScript, Vite; redesigned UI, ocean landing and underwater pages, reads everything from the API), scripts/dev.sh (API :8000 + frontend :3000). Removed the empty placeholders app/ and notebooks/. .gitignore: *.log, .gemini/. README: run instructions and layout. AI_CONTEXT.md: web app is FastAPI + React; src/api, src/species_info and frontend/ added to the layout (Dev A).
- Checked: frontend typecheck + build, uv run pytest 188 passed, scripts/dev.sh starts both; uploaded Florida run renders from the API (0 snapshot requests).
- Open issues: src/ kept as is (renaming it would break every import and Dev B's open branch). frontend/public/snapshot is empty on purpose; the frontend silently falls back to it if the API is down.

## 2026-11-19 — Upload location checks, clearer method names
- Branch: fix/upload-locations. Changed: src/api/upload.py, tests/test_api_server.py, frontend/src/{screens/Datasets,Overview,Biodiversity,Performance,components/SampleMap}.tsx.
- Upload: a sample-locations sheet whose sample IDs match no sample of the upload is now rejected with a message (no counts table: "needs the read-counts table too"; otherwise "None of the sample IDs ..."), instead of the locations being dropped silently. The upload page disables Run analysis and explains when a locations sheet is chosen without counts; the counts hint now gives the real columns (asv_id, sample_id, read_count).
- Performance table labels: "Our model (CNN + DNA check)" and "CNN alone (no DNA check)" (display only; API method names unchanged). Empty map: says locations were not uploaded and how to add them.
- Tests: uv run pytest, 190 passed (2 new rejection cases). FASTA-only uploads behave as before (one sample "uploaded", no map).
