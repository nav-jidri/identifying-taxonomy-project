# shared_data/models: trained CNN backups

Each folder is a `reference_dir/model/` as written by `src.models.train` (`model.pt`, `labels.json`, `temperature.json`, `config.json`). Both use the 6,346-species reference in `shared_data/reference` (train split), seed 0, 12S MiFish-U. To use one, copy it to `<reference_dir>/model/`. About 7 MB each.

| | v2 (final) | v1 (first model) |
|---|---|---|
| Training substitution rate | U(0, 0.03) | U(0, 0.01) |
| Temperature T | 1.043 | 1.242 |
| tau (species) | 0.75 | 0.75 |
| tau_genus / tau_family | 0.30 / 0.30 | not set (tau 0.75 is used for every rank) |
| Clean test species accuracy | 0.7638 | 0.7537 |
| Epochs run | 11 | 14 |
| Trained on commit | e367efe (merge of PR #26, `develop`, 2026-11-17) | c603ef8 (T12 model code, PR #7); calibration and tau 0.75 added at 2c42856 (PR #9), 2026-11-15 |

`v2/config.json` is the final model used for `shared_data/runs`; `v1/` is what `completeness_v1/` and the "v1" numbers in `docs/RESULTS_DEV_A.md` refer to. Training is deterministic only up to MPS non-determinism; retraining the same seed can differ slightly.
