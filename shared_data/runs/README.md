# shared_data/runs: final backend outputs for the frontend

All files are contract-format (see AI_CONTEXT.md section 5). The CNN is model **v2** (`tau` 0.75, `tau_genus` = `tau_family` = 0.30, trained with substitution rate 0.03) unless a file says v1. MMseqs2 and BLAST ran on the same reference (`shared_data/reference`). Read counts are only a rough proxy for abundance.

| File | Content | Model |
|---|---|---|
| `real_run/predictions.tsv` | cnn, mmseqs2 and blast calls for the 104 real ASVs (cluster_id filled for the CNN) | v2 |
| `real_run/probabilities.parquet` | CNN species probabilities (prob >= 1e-4) | v2 |
| `real_run/diversity.tsv` | hard (all methods) and soft (CNN) diversity per sample | v2 |
| `real_run/novelty_umap.tsv` | 2-D UMAP of the uncertain CNN ASVs with cluster_id | v2 |
| `real_run/run_summary.json` | counts and timings of the run | v2 |
| `mock_run/*` | same five files for the 617-ASV mock, plus `metrics.tsv` (accuracy, macro P/R/F1, ECE per method, rank, subset) | v2 |
| `mock/truth.tsv`, `samples.tsv`, `diversity_truth.tsv`, `asv_table.tsv` | mock community ground truth and read counts (`data/mock`, seed 0, 1 to 3 ASVs per species) | n/a |
| `completeness/results.tsv` | reference-completeness experiment, 0/20/40/60% removed x 3 reps, per-run CNN trained with v2 defaults | v2 |
| `completeness_v1/results.tsv` | the same experiment with the first model | v1 |
| `figures/*.png` | accuracy by rank, completeness, hard vs soft diversity, novelty UMAP, reliability (test split) | v2 |
| `agreement.tsv` | method agreement on the 104 real ASVs: for each pair and rank (species, genus; a species call also counts at genus) how many ASVs both assign, how many with the same taxon, only one assigns, neither | v2 |

The full outputs (`data/runs/`, `data/mock`, model weights) stay on Dev A's machine and are not committed.
