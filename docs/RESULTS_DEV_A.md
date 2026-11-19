# Dev A results (data, model, novelty, diversity)

Numbers come from `docs/DEVELOPMENT_LOG.md` and the runs of 2026-11-15 (`data/runs/*`). Seed 0 throughout. Read counts are only a rough proxy for abundance (PCR bias).

## T10 Reference database (12S MiFish-U, bony fish + sharks/rays)
- NCBI matches 62,633, parsed 62,359, binomial names 58,301, MiFish-U inserts (140–220 bp) 30,797, genus + family lineage 30,768, after removing sequences shared across species (7,562) and duplicates: **10,160 sequences = 7,466 species, 2,868 genera, 512 families**.
- Split: train 6,763 / val 418 / test 1,486 / heldout 1,493 (1,120 species, all of them never seen in training). 562 rows have no `order` (NCBI has none for those families).
- **Limitation:** 2,249 species had a MiFish-U sequence identical to another species'; **1,505 (66.9%) have no sequence left** in the reference (625 genera). Most affected: Sebastes 58, Takifugu 19, Schizothorax 18, Triplophysa 18, Sinocyclocheilus 18, Chaetodon 17, Hypoplectrus 17, Cottus 14, Siganus 12, Salvelinus 12.

## T12 CNN classifier (6,346 species classes)
- Species-level test accuracy **0.7537** (n = 1,486); early stop at epoch 14 (best validation loss 1.240 at epoch 9); training time **159 s on MPS**. Train loss 0.09 vs validation loss 1.37 at the end (the model is overconfident, which motivates calibration).
- Test sequences are from species that also have training sequences, so this is accuracy on known species, not novelty detection.

## T13 Calibration and threshold
- Temperature **T = 1.242**. Test ECE (15 bins) **0.0627 → 0.0347**, test NLL 1.298 → 1.227; validation ECE 0.0596 → 0.0433.
- tau chosen on validation + a seeded half of the held-out species (560 species, 759 sequences; the other half is untouched for evaluation) with a balanced score, 0.5 × (known correct at species + held-out refused): **tau = 0.75** (score 0.692; 0.70 → 0.686, 0.80 → 0.688, 0.95 → 0.617).
- At tau 0.75: known sequences correct at species 56.0% (coverage 59.1%, accuracy of assigned 94.7%); held-out sequences refused 82.3%, so **17.7% of sequences from novel species are still named as a known species**.

## T30 Novelty (UMAP + HDBSCAN on CNN embeddings of low-confidence ASVs; default min_cluster_size 3)
- **Reference benchmark** (734 novel sequences from the 560 untouched held-out species vs 734 known): novelty recall 0.824, AUROC 0.791, known flagged 0.396. Of the novel sequences, 17.6% were called at species level (named as a known species), 18.8% at genus, 24.1% at family and 39.5% unresolved; genus calls are in the correct genus 93.5% (n = 138), family calls in the correct family 98.3% (n = 177).
- Clusters (896 uncertain ASVs, 67.5% novel): min_cluster_size 5 → 62 clusters, 24.9% noise, ARI 0.189 species / 0.271 genus; **min_cluster_size 3 → 122 clusters, 16.3% noise, median purity 0.67, 90 clusters > 50% novel, ARI 0.292 species / 0.402 genus**. Clusters follow genus structure but novel share is near the base rate: a cluster is evidence of a shared lineage, not proof of novelty.
- **Multi-ASV mock** (61 novel ASVs from 29 species vs 527 known, held-out tuning half excluded): recall 0.836, AUROC 0.693, known flagged 0.533; 54 clusters, ARI 0.726 (species = genus here), but novel ASVs are not enriched in clusters (14.4% vs 15.4% base rate); clusters mainly group variants of one species. AUROC is lower than in the benchmark because the mock's known ASVs carry mutations, so more of them are flagged (53% vs 40%).

## T24 Evaluation on the multi-ASV mock (617 ASVs: 527 known, 90 novel; calibrated CNN at tau 0.75)
| rank | known acc / P / R / F1 | novel acc / P / R / F1 | all acc |
|---|---|---|---|
| species | 0.433 / 0.521 / 0.454 / 0.475 | 0.000 (any species call is wrong) | 0.370 |
| genus | 0.594 / 0.733 / 0.632 / 0.663 | 0.400 / 0.468 / 0.397 / 0.421 | 0.566 |
| family | 0.797 / 0.885 / 0.775 / 0.810 | 0.611 / 0.657 / 0.570 / 0.597 | 0.770 |

- Unassigned ASVs count as no call (wrong), so species accuracy is roughly coverage times the accuracy of assigned calls. P/R/F1 are macro averages over the true taxa at that rank.
- ECE (15 bins, CNN, species, known): **0.027** over species-rank calls only (confident calls, the easy region); **0.082** over all known ASVs with the top species probability (stricter overall check).
- 23.3% of the 90 novel ASVs are wrongly assigned at species level (reference benchmark: 17.6% of sequences).

## CNN vs MMseqs2 vs BLAST on the multi-ASV mock (accuracy over known / all ASVs)
| method | species | genus | family | novel ASVs wrongly named at species level |
|---|---|---|---|---|
| CNN v2 (final, tau 0.75, tau_genus = tau_family = 0.30) | 0.455 / 0.389 | 0.858 / 0.828 | 0.960 / 0.951 | 28.9% (26 of 90) |
| CNN v1 (tau 0.75 at every rank) | 0.433 / 0.370 | 0.594 / 0.566 | 0.797 / 0.770 | 23.3% (21 of 90) |
| MMseqs2 | 0.387 / 0.331 | 0.827 / 0.789 | 0.962 / 0.961 | 7.8% (7 of 90) |
| BLAST | 0.397 / 0.339 | 0.833 / 0.796 | 0.958 / 0.959 | 7.8% (7 of 90) |

On the mock, the final CNN (v2) is ahead of alignment at species (0.389 vs 0.331-0.339) and genus level (0.828 vs 0.789-0.796) and slightly behind at family (0.951 vs 0.959-0.961). Its main weakness is novel species: it names 28.9% of novel sequences as a known species, against 7.8% for MMseqs2 and BLAST, whose 98% identity cut-off is a more conservative species filter. (Model v1 was ahead of alignment only at species level; see "Model v2".)

## Model v2 (final): robustness to sequence variation and rank-specific thresholds
**What changed.** (1) Training substitution rate U(0, 0.03) instead of U(0, 0.01); indels unchanged. (2) Separate fallback thresholds: species tau stays 0.75 (balanced objective, unchanged); tau_genus and tau_family are chosen by a sweep 0.10-0.95 on validation + the held-out tuning half, maximising (correct calls - wrong calls) / n at that rank (no call = 0, ties to the lowest value); both came out at **0.30**. (3) Temperature still fitted on clean validation sequences (T 1.242 -> 1.043). Clean test species accuracy 0.7537 -> 0.7638.
**Why.** v1 reached 0.754 on clean held-out sequences but only 0.433 on mutated mock ASVs and left 138 of 617 mock ASVs unresolved, because a single tau at every rank discards genus and family information that is usually right.
**How it was decided.** On a separate validation mock (`data/mock_val`, seed 1, 525 ASVs: 443 known, 82 novel), with a rule fixed in advance: adopt the best variant only if genus accuracy (all) improves by >= 0.05, novel wrongly named rises by <= 0.02 and clean test accuracy drops by <= 0.02; if both variants pass, the higher genus accuracy wins. `data/mock` (seed 0) stayed the final test set. v2b = v2 + temperature fitted on 5 augmented copies of each validation sequence (`aug_calibration`), the calibrated alternative.

| `data/mock_val` | v1 | v2 (adopted) | v2b |
|---|---|---|---|
| tau / tau_genus / tau_family | 0.75 / 0.75 / 0.75 | 0.75 / 0.30 / 0.30 | 0.75 / 0.35 / 0.35 |
| T | 1.242 | 1.043 | 0.993 |
| clean test species accuracy | 0.7537 | 0.7638 | 0.7638 |
| known species / genus / family | 0.433 / 0.614 / 0.786 | 0.366 / 0.824 / 0.926 | 0.391 / 0.815 / 0.921 |
| novel species / genus / family | 0 / 0.183 / 0.427 | 0 / 0.451 / 0.659 | 0 / 0.451 / 0.659 |
| all species / genus / family | 0.366 / 0.547 / 0.730 | 0.309 / 0.766 / 0.884 | 0.330 / 0.758 / 0.880 |
| novel wrongly named at species | 12.2% | 12.2% | 13.4% |
| unresolved (of 525) | 139 | 44 | 48 |
| ECE, species-rank calls / all known ASVs | 0.048 / 0.064 | 0.039 / 0.093 | 0.028 / 0.079 |

Both variants passed (genus +0.219 and +0.211, novel leakage +0.000 and +0.012, clean accuracy +0.010); v2 won on genus accuracy.

**Before / after on the final test mock (`data/mock`, 617 ASVs: 527 known, 90 novel).**

| CNN | v1 | v2 |
|---|---|---|
| known species / genus / family | 0.433 / 0.594 / 0.797 | 0.455 / 0.858 / 0.960 |
| novel genus / family | 0.400 / 0.611 | 0.656 / 0.900 |
| all species / genus / family | 0.370 / 0.566 / 0.770 | 0.389 / 0.828 / 0.951 |
| novel wrongly named at species | 23.3% (21 of 90) | 28.9% (26 of 90) |
| status assigned / low_confidence / unresolved | 267 / 212 / 138 | 276 / 320 / 21 |
| ECE, all known ASVs | 0.082 | 0.107 |
| novelty recall / AUROC / ARI (T30 evaluation) | 0.767 / 0.665 / 0.658 | 0.711 / 0.638 / 0.564 |

- **Novel leakage.** On the validation mock novel leakage was unchanged (12.2%); on the final test mock it rose from 23.3% (v1) to 28.9% (v2), i.e. 21 -> 26 of 90 novel ASVs, within the sampling uncertainty of ~±5 points at n = 90. v2 was adopted on the validation mock by a rule fixed in advance; the test result is reported as observed, not used to re-select.
- **Calibration trade-off.** All-known ECE is 0.107 (v2) vs 0.082 (v1) on `data/mock` (0.093 vs 0.064 on the validation mock); T moved close to 1 because stronger augmentation makes the model less over-confident on clean sequences. v2b (`aug_calibration`) had the better species-call ECE on the validation mock (0.028 vs 0.039, all-known 0.079 vs 0.093) and the same trained network.
- **Species accuracy on mutated ASVs.** On the validation mock species accuracy fell (known 0.433 -> 0.366) while genus and family rose strongly; on the final test mock it rose slightly (known 0.433 -> 0.455), so no consistent species-level gain or loss is established. The gains are at genus and family.

### Completeness experiment (v2)
Same protocol as v1 (12 runs, `data/mock`); each run trains with the v2 defaults. Mean ± sd over 3 reps. Previous results: "Completeness experiment (v1)".

Species and genus accuracy on all mock ASVs:

| removed | R | CNN species | CNN genus | MMseqs2 species | MMseqs2 genus | BLAST species | BLAST genus |
|---|---|---|---|---|---|---|---|
| 0% | 1.000 | 0.418 ± 0.068 | 0.802 ± 0.043 | 0.331 ± 0.000 | 0.789 ± 0.000 | 0.339 ± 0.000 | 0.796 ± 0.000 |
| 20% | 0.800 | 0.392 ± 0.030 | 0.713 ± 0.035 | 0.272 ± 0.021 | 0.682 ± 0.021 | 0.279 ± 0.021 | 0.687 ± 0.023 |
| 40% | 0.600 | 0.301 ± 0.021 | 0.608 ± 0.019 | 0.212 ± 0.008 | 0.557 ± 0.028 | 0.217 ± 0.009 | 0.561 ± 0.025 |
| 60% | 0.400 | 0.212 ± 0.011 | 0.468 ± 0.053 | 0.136 ± 0.009 | 0.432 ± 0.033 | 0.139 ± 0.008 | 0.430 ± 0.036 |

Absolute error of diversity vs truth (richness / Shannon, mean over the 10 mock samples):

| removed | hard CNN richness | hard CNN Shannon | hard MMseqs2 richness | hard MMseqs2 Shannon | hard BLAST richness | hard BLAST Shannon | soft CNN richness | soft CNN Shannon |
|---|---|---|---|---|---|---|---|---|
| 0% | 14.83 ± 2.27 | 0.70 ± 0.13 | 16.40 ± 0.00 | 0.81 ± 0.00 | 16.20 ± 0.00 | 0.77 ± 0.00 | 13.82 ± 0.63 | 0.24 ± 0.01 |
| 20% | 14.50 ± 0.96 | 0.68 ± 0.07 | 18.63 ± 0.93 | 0.96 ± 0.06 | 18.50 ± 0.87 | 0.92 ± 0.05 | 13.08 ± 0.73 | 0.23 ± 0.01 |
| 40% | 18.60 ± 0.95 | 0.97 ± 0.10 | 21.27 ± 0.15 | 1.24 ± 0.03 | 21.30 ± 0.20 | 1.22 ± 0.03 | 15.38 ± 0.72 | 0.25 ± 0.02 |
| 60% | 20.17 ± 0.21 | 1.08 ± 0.01 | 24.20 ± 0.40 | 1.62 ± 0.08 | 24.07 ± 0.45 | 1.58 ± 0.06 | 15.98 ± 1.10 | 0.26 ± 0.00 |

- CNN genus accuracy at 0 / 20 / 40 / 60% removed: 0.802 / 0.713 / 0.608 / 0.468 (v1: 0.595 / 0.558 / 0.457 / 0.322); species 0.418 / 0.392 / 0.301 / 0.212 (v1: 0.401 / 0.381 / 0.300 / 0.194). The CNN stays ahead of alignment at species level and is now on par with or ahead of it at genus level at every fraction (the 0% genus difference, 0.802 vs 0.789-0.796, is smaller than the run-to-run sd of 0.043).
- Soft Shannon error stays flat (0.23-0.26) as in v1; hard CNN Shannon error at 60% removed is 1.08 (v1 1.16) against 1.58-1.62 for the alignment baselines.

## Verified species calls (cnn_verified)
**Why.** The CNN is closed-set: a sequence from a species it has never seen is mapped onto the nearest known relative, often with high confidence (v2 names 28.9% of novel mock ASVs as a known species). An alignment can check that claim directly: if the called species has no reference sequence similar to the ASV, the call is not supported.

**Rule.** Start from the CNN v2 call. A species call S is kept only if the ASV aligns (BLASTn megablast against the train+val database used by the baselines, `max_target_seqs` 1000) to at least one reference sequence of species S with identity >= `verify_identity` and coverage (alignment length / query length) >= 0.9. If not, the call falls back exactly as in the CNN: genus probability sum against tau_genus, then family against tau_family, else unresolved. Genus, family and unresolved CNN calls are unchanged; confidence is the CNN probability at the reported rank. Implemented in `src/models/verify.py`; no retraining. The method value is `cnn_verified`.

**`verify_identity` = 0.97**, chosen on the validation mock (`data/mock_val`) only by the balanced species score 0.5 x (known correct at species + novel not named at species), ties to the lowest value:

| id_min | known correct at species | novel named as known species | score |
|---|---|---|---|
| 0.93 | 0.366 | 12.2% | 0.622 |
| 0.94 | 0.366 | 11.0% | 0.628 |
| 0.95 | 0.359 | 8.5% | 0.637 |
| 0.96 | 0.354 | 8.5% | 0.635 |
| **0.97** | 0.348 | 7.3% | **0.637** |
| 0.975 | 0.330 | 7.3% | 0.628 |
| 0.98 | 0.251 | 6.1% | 0.595 |
| 0.985 | 0.135 | 2.4% | 0.556 |
| 0.99 | 0.027 | 0.0% | 0.514 |

The score is flat between 0.95 and 0.97 (0.6368 vs 0.6372), so the choice is not sensitive inside that range; above 0.975 known species are lost quickly because mock variants carry up to 3 substitutions.

**Validation mock (`data/mock_val`, 443 known, 82 novel)**

| method | species all / known | genus all / known / novel | family all / known / novel | novel named as known species | unresolved |
|---|---|---|---|---|---|
| cnn | 0.309 / 0.366 | 0.766 / 0.824 / 0.451 | 0.884 / 0.926 / 0.659 | 12.2% (10) | 44 |
| cnn_verified | 0.293 / 0.348 | 0.766 / 0.824 / 0.451 | 0.884 / 0.926 / 0.659 | 7.3% (6) | 44 |
| mmseqs2 | 0.310 / 0.368 | 0.676 / 0.758 / 0.232 | 0.918 / 0.944 / 0.780 | 4.9% (4) | 37 |
| blast | 0.324 / 0.384 | 0.690 / 0.767 / 0.268 | 0.914 / 0.937 / 0.793 | 7.3% (6) | 38 |

**Final test mock (`data/mock`, 617 ASVs: 527 known, 90 novel)**

| method | species all / known | genus all / known / novel | family all / known / novel | novel named as known species | unresolved |
|---|---|---|---|---|---|
| cnn | 0.389 / 0.455 | 0.828 / 0.858 / 0.656 | 0.951 / 0.960 / 0.900 | 28.9% (26) | 21 |
| cnn_verified | 0.355 / 0.416 | 0.828 / 0.858 / 0.656 | 0.951 / 0.960 / 0.900 | 18.9% (17) | 21 |
| mmseqs2 | 0.331 / 0.387 | 0.789 / 0.827 / 0.567 | 0.961 / 0.962 / 0.956 | 7.8% (7) | 23 |
| blast | 0.339 / 0.397 | 0.796 / 0.833 / 0.578 | 0.959 / 0.958 / 0.967 | 7.8% (7) | 24 |

Verification removes 9 of the 26 novel-ASV species errors on the final mock (28.9% -> 18.9%) and costs 3.4 points of species accuracy; `cnn_verified` stays ahead of both baselines at species and genus level and about 1 point behind them at family. It leaves 17 novel ASVs named as known species, against 7 for the baselines. Genus and family accuracy did not change on either mock (the fallback almost always lands in the genus of the rejected species).

**Real data (104 ASVs, final model):** status counts assigned / low_confidence / unresolved: cnn 68 / 31 / 5, **cnn_verified 64 / 35 / 5**, mmseqs2 65 / 32 / 7, blast 66 / 31 / 7. Verification downgrades 4 CNN species calls to genus: asv_000032 (*Gobiosoma ginsburgi*; MMseqs2 and BLAST name *G. robustum*), asv_000052 (*Bathygobius lacertus*), asv_000071 (*Myrophis punctatus*) and asv_000080 (*Gobionellus oceanicus*). Genus agreement stays 100% for every pair, and the one species disagreement of the CNN (asv_000032) disappears: `cnn_verified` and MMseqs2 agree on all 59 ASVs that both name at species level (`shared_data/runs/agreement.tsv` has all six pairs). Hard Shannon median over samples: cnn 2.315, cnn_verified 2.298, mmseqs2 and blast 1.376 (the dominant asv_000001 is still a genus call for the CNN, see "Model v2").

**Caveats.** Leakage estimates vary a lot between mock draws: the CNN names 12.2% of novel ASVs as known species on `mock_val` (n = 82) but 28.9% on `mock` (n = 90); with these sample sizes the sampling uncertainty is about ±5 points, so differences of a few points between methods are not reliable. On both mocks the order of leakage is cnn > cnn_verified > alignment (on `mock_val` cnn_verified equals BLAST at 7.3%). The completeness experiment was run for the CNN only (and the baselines); `cnn_verified` was not part of it.

## Diversity (hard = confident species calls; soft = expected diversity under the CNN posterior)
- Soft richness = expected richness Σ_j [1 − Π_i (1 − P(j|x_i))]; soft Shannon and Simpson = mean of 200 seeded Monte Carlo draws assigning each ASV to one species.
- **Validation on the multi-ASV mock** (10 samples, 617 ASVs, 30.7 true species per sample; error = CNN − truth):

  | | richness MAE / bias | Shannon MAE / bias | Simpson MAE / bias |
  |---|---|---|---|
  | hard | 15.30 / −15.30 | 0.682 / −0.682 | 0.076 / −0.076 |
  | soft (Monte Carlo) | 14.08 / +14.08 | 0.247 / +0.247 | 0.013 / +0.013 |
  | soft, Shannon of expected counts (rejected) | – | 1.564 / +1.564 | 0.038 / +0.038 |

- **Bracket: hard ≤ truth ≤ soft in 10 of 10 samples** for richness, Shannon and Simpson. Richness: truth 30.7, hard 15.4, soft 44.8 (truth sits at 0.51 of the way from hard to soft). Shannon: truth 2.85, hard 2.17, soft 3.10. Simpson: 0.924, 0.849, 0.937. On the multi-ASV mock, hard fell below and soft above the true value in all 10 samples; we report them as empirical lower and upper estimates. Assigning every ASV to its top species gives 34.9 (diagnostic only).

## Real data (Kumar et al. 2022, PRJNA767409, MiFish-U): 21 samples, 104 ASVs
- 24 MiFish libraries, primer detection 87–100%; 3 libraries under 200 reads dropped. 87 of 104 ASVs match the reference at ≥ 97% identity (66 at ≥ 99%), 4 below 90%.
- **Final model (v2), tau 0.75 / 0.30 / 0.30:** 68 species, 29 genus, 2 family, 5 unresolved (MMseqs2 65 / 32 / 7 species / genus-or-family / unresolved assigned, BLAST 66 / 31 / 7); the 36 uncertain ASVs form 6 clusters (34 ASVs) + 2 noise. Diversity medians over samples: **hard** richness 23.0, Shannon 2.315, Simpson 0.854 (MMseqs2 and BLAST: 24.0, 1.376, 0.523); **soft** richness 32.9, Shannon 1.595, Simpson 0.593. The hard Shannon median is much higher than with v1 because the CNN no longer names the dominant ASV at species level: asv_000001 (302,631 reads, 100% identity to *Mugil curema* for MMseqs2 and BLAST) is now a genus call (*Mugil*, 0.985), so it drops out of the hard species table; soft Shannon is unchanged. The numbers below are for the v1 model.
- v1 model: Classification at tau 0.75: **68 species, 11 genus, 8 family, 17 unresolved**; the 36 uncertain ASVs form 4 clusters (30 ASVs) + 6 noise. Per sample (min / median / max ASVs): assigned 13 / 25 / 38, low-confidence 2 / 5 / 9, unresolved 3 / 6 / 10; median share of reads in assigned ASVs 0.93.
- v1 model: diversity medians over samples: **hard** richness 24.0, Shannon 1.387, Simpson 0.544; **soft** richness 33.5, Shannon 1.587, Simpson 0.593. No ground truth exists for real samples.
- Agreement between methods on the 104 real ASVs, final model (v2) (a genus call also counts for the species-level calls above it; "only first/second" = only that method assigns):

| pair | species: both / same | only first / only second / neither | genus: both / same | only first / only second / neither |
|---|---|---|---|---|
| CNN vs MMseqs2 | 60 / 59 | 8 / 5 / 31 | 85 / 85 | 12 / 0 / 7 |
| CNN vs BLAST | 60 / 59 | 8 / 6 / 30 | 88 / 88 | 9 / 0 / 7 |
| MMseqs2 vs BLAST | 65 / 65 | 0 / 1 / 38 | 85 / 85 | 0 / 3 / 16 |

  Genus agreement stays 100% for every pair; the CNN now gives a genus for 12 more ASVs than MMseqs2 (and 9 more than BLAST). There is one new species disagreement: asv_000032, CNN *Gobiosoma ginsburgi* (probability 0.906) vs MMseqs2 and BLAST *Gobiosoma robustum* (identity 0.988); with v1 the CNN stopped at genus Gobiosoma for this ASV.
- v1 model, agreement between methods on the 104 real ASVs (a genus call also counts for the species-level calls above it; "only first/second" = only that method assigns):

| pair | species: both / same | only first / only second / neither | genus: both / same | only first / only second / neither |
|---|---|---|---|---|
| CNN vs MMseqs2 | 60 / 60 (100%) | 8 / 5 / 31 | 77 / 77 (100%) | 2 / 8 / 17 |
| CNN vs BLAST | 61 / 61 (100%) | 7 / 5 / 31 | 78 / 78 (100%) | 1 / 10 / 15 |
| MMseqs2 vs BLAST | 65 / 65 (100%) | 0 / 1 / 38 | 85 / 85 (100%) | 0 / 3 / 16 |

  Whenever two methods both name a taxon they agree; they differ only in which ASVs each is willing to name. No ground truth exists, so agreement is not accuracy.
- Disagreements for the final model (v2), CNN vs MMseqs2 at species level (confidence = probability for the CNN, identity/100 for the baselines):
  - **Only the CNN names a species (8 ASVs, 35 to 1,195 reads):** asv_000036 (*Cyprinodon tularosa* 0.768; MMseqs2 and BLAST genus Cyprinodon 0.988), asv_000042, asv_000052, asv_000054, asv_000071, asv_000079, asv_000080, asv_000095; MMseqs2 gives genus (0.963-1.000) for 7 and family Ophichthidae (0.947) for asv_000071.
  - **Only MMseqs2 names a species (5 ASVs, 62 to 302,631 reads):** asv_000001 (*Mugil curema*, identity 1.000, 302,631 reads; CNN genus *Mugil* 0.985), asv_000021 (*Pogonias cromis*), asv_000027 (*Anchoa hepsetus*), asv_000051 (*Brevoortia tyrannus*), asv_000083 (*Dasyatis say*); BLAST gives the same species as MMseqs2 for all 5 (identity 0.994-1.000); the CNN gives genus with probability 0.616-0.985.
- Disagreements for the v1 model (CNN vs MMseqs2 at species level, real data; confidence = probability for the CNN, identity/100 for the baselines; read counts summed over samples):
  - **Only the CNN names a species (8 ASVs, 49 to 11,308 reads):** MMseqs2 stops at genus for 7 of them (identity 0.963 to 1.000) and at family for 1 (*Myrophis punctatus*, Ophichthidae at 0.947). BLAST stops at genus for 7 and names a species for 1. The CNN species and confidence: *Gobiosoma bosc* 0.858 (11,308 reads), *Opisthonema oglinum* 0.983, *Harengula jaguana* 0.848, *Myrophis punctatus* 0.848, *Bathygobius lacertus* 0.776, *Gobionellus oceanicus* 0.836, *Syngnathus fuscus* 0.889, *Anchoa mitchilli* 0.849. BLAST agrees with the CNN only on *Anchoa mitchilli* (identity 0.982).
  - **Only MMseqs2 names a species (5 ASVs, 21 to 1,869 reads):** BLAST gives the same species in all 5 at the same identity (0.982 to 0.994). The CNN gives only family for 2 (*Ariopsis felis*, Ariidae at 0.958 and 0.959) and genus for 3 (*Gobiosoma robustum*, *Fundulus majalis*, *Mugil trichodon*; genus confidence 0.853 to 0.950).
  - Per-ASV table: see `data/runs/real_run/predictions.tsv`. No ground truth exists for these ASVs, so none of the above says which method is right.
- Why they disagree (v1 model): of the 8 ASVs only the CNN names at species level, 6 have best alignment identity below the 98% species cut-off (0.947–0.976), so alignment stops at genus or family; 1 (asv_000054) has 100% identity but ties between congeneric references, so alignment can only assign the genus while the CNN picks one species; and for 1 (asv_000087, *Anchoa mitchilli*) BLAST agrees with the CNN at 0.982 and only MMseqs2 stops at genus. The 5 ASVs only MMseqs2 names have identity 0.982–0.994, just above the cut-off, where the CNN is the more cautious method.

## Completeness experiment (v1)
12 runs: 0, 20, 40, 60% of reference species removed from train/val (3 reps each, seeds 0-2). Each run trains its own CNN, rebuilds the MMseqs2/BLAST databases and recomputes `in_reference`. Test set: the 617-ASV multi-ASV mock (`data/mock`). R = share of training species remaining.

Species and genus accuracy on all mock ASVs (mean ± sd over 3 reps):

| removed | R | CNN species | CNN genus | MMseqs2 species | MMseqs2 genus | BLAST species | BLAST genus |
|---|---|---|---|---|---|---|---|
| 0% | 1.000 | 0.401 ± 0.032 | 0.595 ± 0.043 | 0.331 ± 0.000 | 0.789 ± 0.000 | 0.339 ± 0.000 | 0.796 ± 0.000 |
| 20% | 0.800 | 0.381 ± 0.040 | 0.558 ± 0.039 | 0.272 ± 0.021 | 0.682 ± 0.021 | 0.279 ± 0.021 | 0.687 ± 0.023 |
| 40% | 0.600 | 0.300 ± 0.021 | 0.457 ± 0.030 | 0.212 ± 0.008 | 0.557 ± 0.028 | 0.217 ± 0.009 | 0.561 ± 0.025 |
| 60% | 0.400 | 0.194 ± 0.011 | 0.322 ± 0.015 | 0.136 ± 0.009 | 0.432 ± 0.033 | 0.139 ± 0.008 | 0.430 ± 0.036 |

Absolute error of diversity vs truth, mean over the 10 mock samples (mean ± sd over 3 reps):

| removed | hard CNN richness | hard CNN Shannon | hard MMseqs2 richness | hard MMseqs2 Shannon | hard BLAST richness | hard BLAST Shannon | soft CNN richness | soft CNN Shannon |
|---|---|---|---|---|---|---|---|---|
| 0% | 14.73 ± 0.81 | 0.68 ± 0.05 | 16.40 ± 0.00 | 0.81 ± 0.00 | 16.20 ± 0.00 | 0.77 ± 0.00 | 13.98 ± 0.28 | 0.25 ± 0.01 |
| 20% | 14.87 ± 1.10 | 0.69 ± 0.09 | 18.63 ± 0.93 | 0.96 ± 0.06 | 18.50 ± 0.87 | 0.92 ± 0.05 | 13.39 ± 0.60 | 0.24 ± 0.01 |
| 40% | 18.73 ± 0.92 | 0.95 ± 0.10 | 21.27 ± 0.15 | 1.24 ± 0.03 | 21.30 ± 0.20 | 1.22 ± 0.03 | 15.34 ± 0.53 | 0.24 ± 0.01 |
| 60% | 21.30 ± 0.20 | 1.16 ± 0.03 | 24.20 ± 0.40 | 1.62 ± 0.08 | 24.07 ± 0.45 | 1.58 ± 0.06 | 15.97 ± 0.77 | 0.26 ± 0.01 |

- Soft Shannon error stays flat (~0.25) as species are removed, while hard-mode Shannon error grows for every method. Shannon depends on how reads are grouped, not on whether the groups are named correctly: soft mode assigns every sequence somewhere, even to a relative when its species is missing, so community structure is kept; hard mode drops more uncertain sequences as the reference shrinks. Soft richness overestimates by a roughly constant 13-16 species. The 0% CNN accuracy (0.401) is a mean over 3 training seeds; the single pipeline model scored 0.370.

## Limitations
- **Novel species are the CNN's main weakness:** on the final mock it names 28.9% of novel sequences as a known species (26 of 90, ±5 points sampling uncertainty), against 7.8% for MMseqs2 and BLAST; rank fallback and the novelty step (recall 0.71, AUROC 0.64 on the mock) only partly compensate. `cnn_verified` (alignment check of species calls) lowers it to 18.9% on the final mock (12.2% -> 7.3% on the validation mock).
- One marker (12S MiFish-U) and one real dataset; the sequence-identity limit above removes species the model can never name.
- With the v1 model, thresholding alone lets 17.7% of sequences from novel species through as known species (82.3% refused).
- Soft richness overestimates and hard richness underestimates; report both as empirical bounds (observed on simulated data).
- Calibration was fitted on clean reference sequences; under simulated sequencing variation (mock) all-known ECE rises from 0.035 to 0.082 (v1) and is 0.107 for the final model v2 (calibration trade-off of the stronger augmentation; v2b with augmented calibration is the alternative).
- Final model v2 on real data: the dominant ASV of the sample set (asv_000001, 302,631 reads) is only called at genus level, so hard-mode Shannon for the CNN differs strongly from the alignment baselines; use soft mode or the baselines for that quantity.
- Soft richness assumes ASVs are independent, which inflates it when a species has several variant ASVs.
- Species accuracy (0.754) is measured on held-out sequences of species seen in training, i.e. accuracy on known species.
- Mock communities are simulated (0–3 substitutions per variant); real samples have no truth.
