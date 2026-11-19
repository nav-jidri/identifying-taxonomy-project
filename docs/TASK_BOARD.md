# TASK_BOARD.md

Backend freeze: **Sunday night**. Frontend Mon–Tue · report + demo Wed · submit Thu.
Each dev edits only their own section. Status: `todo` · `doing` · `review` · `done` · `blocked`.

## Dev A — data and ML (MacBook Pro M3 Pro)

| ID | Task | When | Depends on | Status | Branch / PR | Notes |
|---|---|---|---|---|---|---|
| T00 | Repo setup | Fri night | — | done | PR #1 | |
| T10 | Reference DB + split | Fri night → Sat AM | T00 | done | PR #5 | 10,160 seqs, 7,466 species; in shared_data/reference |
| T11a | Pick real dataset | Fri night | — | done | no PR (decision) | Kumar et al. 2022, PRJNA767409, MiF* libraries |
| T11 | Real eDNA → ASVs | Sat (background) | T11a | done | PR #8 | 21 samples, 104 ASVs in shared_data/real |
| T12 | Encoding + CNN + train + classify | Sat | T20 fixtures (then T10) | done | PR #7 | species test accuracy 0.754 |
| T13 | Calibration + τ | Sat PM | T12 | done | PR #9 | T = 1.242, tau 0.75 |
| T30 | Novelty clustering | Sun AM | T13 | done | PR #10 | benchmark in docs/DEVELOPMENT_LOG.md |
| T40-run | Run completeness experiment | Sun PM | T13, T23, T24, T40 | done | no PR (run) | 12 runs (4 fractions x 3 reps), results in data/runs/completeness |
| T24 | Evaluation metrics | Sat PM | T20 | done | PR #18 | taken over from Dev B, agreed |
| V | cnn_verified (species calls checked by alignment) | 18 Nov | T13 | done | PR #32 | id_min 0.97; novel named as species 28.9% -> 18.9% on mock |
| F1 | Species info lookup (GBIF, WoRMS, Wikipedia) | 19 Nov | — | done | PR #33 | cache in shared_data/species_cache |
| F2 | API service layer + offline snapshot | 19 Nov | F1 | done | PR #34 | contract in docs/API_CONTRACT.md |
| F3 | API server, upload pipeline, reports | 19 Nov | F2 | done | PR #35 | Florida upload reproduces florida_real in ~26 s |
| F4 | React frontend in frontend/, scripts/dev.sh, layout docs | 19 Nov | F3 | done | PR #36 | every page reads from the API |
| F5 | Upload location checks, clearer method names | 19 Nov | F4 | done | PR #38 | |

## Dev B — baselines and analysis (MacBook Air M2)

| ID | Task | When | Depends on | Status | Branch / PR | Notes |
|---|---|---|---|---|---|---|
| T20 | Synthetic reference + mock communities | Fri night | T00 | done | feat/T20-simulator | FIRST: unblocks Dev A |
| T21 | Diversity metrics | Fri night → Sat AM | — | done | feat/T21-diversity | |
| T23 | MMseqs2 + BLAST baselines | Sat | T20 | done | PR #19 | rerun on shared_data/reference after T10 |
| T40 | Completeness harness | Sat night | T21, T23, T24 | done | PR #20 | Dev A runs it |
| T41 | run_pipeline + figures | Sun | all above | review | feat/T41-pipeline | integration test on fixtures |

## Sunday-night freeze checklist

- [ ] `uv run pytest` passes on both Macs (Dev A Mac: 190 passed; Dev B to confirm)
- [x] `run_pipeline` on mocks (real reference) → predictions, diversity, metrics, novelty
- [x] `run_pipeline` on the real dataset → predictions, diversity (no truth)
- [x] completeness `results.tsv` with 0/20/40/60% × 3 reps
- [x] all figures generated from scripts
- [x] `develop` merged to `main`, tag `backend-v1`

## Fallbacks if time runs out (in this order)

1. Real dataset not processed by Sun noon → demo it later, results stand on mocks + held-out data.
2. BLAST dropped, keep MMseqs2 as the baseline.
3. Completeness reps 3 → 2.
4. Never drop: CNN + calibration, MMseqs2 baseline, diversity hard/soft, completeness experiment.
