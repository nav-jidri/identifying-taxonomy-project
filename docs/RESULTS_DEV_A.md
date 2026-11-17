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
| CNN (tau 0.75) | 0.433 / 0.370 | 0.594 / 0.566 | 0.797 / 0.770 | 23.3% (21 of 90) |
| MMseqs2 | 0.387 / 0.331 | 0.827 / 0.789 | 0.962 / 0.961 | 7.8% (7 of 90) |
| BLAST | 0.397 / 0.339 | 0.833 / 0.796 | 0.958 / 0.959 | 7.8% (7 of 90) |

CNN is slightly better at species level; alignment is better at genus/family and safer on novel species; the CNN is less robust to sequence variation (test accuracy 0.754 on clean sequences vs 0.433 on mutated mock ASVs). The CNN's lower genus/family accuracy partly reflects its rank fallback: it reports genus or family only when species is below tau, and unresolved ASVs count as wrong.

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
- Classification at tau 0.75: **68 species, 11 genus, 8 family, 17 unresolved**; the 36 uncertain ASVs form 4 clusters (30 ASVs) + 6 noise. Per sample (min / median / max ASVs): assigned 13 / 25 / 38, low-confidence 2 / 5 / 9, unresolved 3 / 6 / 10; median share of reads in assigned ASVs 0.93.
- Diversity medians over samples: **hard** richness 24.0, Shannon 1.387, Simpson 0.544; **soft** richness 33.5, Shannon 1.587, Simpson 0.593. No ground truth exists for real samples.
- Agreement between methods on the 104 real ASVs (a genus call also counts for the species-level calls above it; "only first/second" = only that method assigns):

| pair | species: both / same | only first / only second / neither | genus: both / same | only first / only second / neither |
|---|---|---|---|---|
| CNN vs MMseqs2 | 60 / 60 (100%) | 8 / 5 / 31 | 77 / 77 (100%) | 2 / 8 / 17 |
| CNN vs BLAST | 61 / 61 (100%) | 7 / 5 / 31 | 78 / 78 (100%) | 1 / 10 / 15 |
| MMseqs2 vs BLAST | 65 / 65 (100%) | 0 / 1 / 38 | 85 / 85 (100%) | 0 / 3 / 16 |

  Whenever two methods both name a taxon they agree; they differ only in which ASVs each is willing to name. No ground truth exists, so agreement is not accuracy.
- Disagreements (CNN vs MMseqs2 at species level, real data; confidence = probability for the CNN, identity/100 for the baselines; read counts summed over samples):
  - **Only the CNN names a species (8 ASVs, 49 to 11,308 reads):** MMseqs2 stops at genus for 7 of them (identity 0.963 to 1.000) and at family for 1 (*Myrophis punctatus*, Ophichthidae at 0.947). BLAST stops at genus for 7 and names a species for 1. The CNN species and confidence: *Gobiosoma bosc* 0.858 (11,308 reads), *Opisthonema oglinum* 0.983, *Harengula jaguana* 0.848, *Myrophis punctatus* 0.848, *Bathygobius lacertus* 0.776, *Gobionellus oceanicus* 0.836, *Syngnathus fuscus* 0.889, *Anchoa mitchilli* 0.849. BLAST agrees with the CNN only on *Anchoa mitchilli* (identity 0.982).
  - **Only MMseqs2 names a species (5 ASVs, 21 to 1,869 reads):** BLAST gives the same species in all 5 at the same identity (0.982 to 0.994). The CNN gives only family for 2 (*Ariopsis felis*, Ariidae at 0.958 and 0.959) and genus for 3 (*Gobiosoma robustum*, *Fundulus majalis*, *Mugil trichodon*; genus confidence 0.853 to 0.950).
  - Per-ASV table: see `data/runs/real_run/predictions.tsv`. No ground truth exists for these ASVs, so none of the above says which method is right.
- Why they disagree: of the 8 ASVs only the CNN names at species level, 6 have best alignment identity below the 98% species cut-off (0.947–0.976), so alignment stops at genus or family; 1 (asv_000054) has 100% identity but ties between congeneric references, so alignment can only assign the genus while the CNN picks one species; and for 1 (asv_000087, *Anchoa mitchilli*) BLAST agrees with the CNN at 0.982 and only MMseqs2 stops at genus. The 5 ASVs only MMseqs2 names have identity 0.982–0.994, just above the cut-off, where the CNN is the more cautious method.

## Limitations
- One marker (12S MiFish-U) and one real dataset; the sequence-identity limit above removes species the model can never name.
- Thresholding alone lets 17.7% of sequences from novel species through as known species (82.3% refused).
- Soft richness overestimates and hard richness underestimates; report both as empirical bounds (observed on simulated data).
- Calibration was fitted on clean reference sequences; under simulated sequencing variation (mock) ECE rises from 0.035 to 0.082.
- Soft richness assumes ASVs are independent, which inflates it when a species has several variant ASVs.
- Species accuracy (0.754) is measured on held-out sequences of species seen in training, i.e. accuracy on known species.
- Mock communities are simulated (0–3 substitutions per variant); real samples have no truth.
