# AI_CONTEXT.md — read this before doing anything

Paste this whole file at the start of every new AI chat, then paste one task prompt from TASK_PROMPTS.md.
You are helping a 2-person student team. Follow the contracts below exactly. **Do not change any file
format, column name, function signature or directory owner.** If you think a contract must change, stop
and say so instead of changing it.

## 1. Project

**Identifying Taxonomy and Assessing Biodiversity in Oceans from eDNA** (mini-project 24AIM57, NHCE).

Pipeline: 12S eDNA sequences → 1D CNN taxonomic classifier with calibrated confidence → low-confidence
sequences clustered (UMAP + HDBSCAN) as possible novel taxa → biodiversity indices per sample (richness,
Shannon, Simpson) from hard calls and from probabilistic (soft) abundance → compared against MMseqs2 and
BLAST baselines → **reference-completeness experiment** (remove 20/40/60% of reference species, measure how
accuracy and biodiversity estimates degrade). A web app sits on top: a FastAPI server (`src/api`, contract in
`docs/API_CONTRACT.md`) and a React frontend (`frontend/`) that reads everything from that API.

## 2. Locked decisions

- **One marker only: 12S rRNA, MiFish-U region** (insert ~163–185 bp after primer removal).
  MiFish-U primers (Miya et al. 2015, verify before use):
  F `GTCGGTAAAACTCGTGCCAGC`, R `CATAGTGGGGTATCTAATCCCAGTTTG`.
- **Taxa:** bony fish (Actinopterygii) and sharks/rays (Chondrichthyes). Other vertebrates optional.
- **Training labels come from reference sequences**, not raw eDNA (raw reads are unlabelled). Reads are
  simulated from reference sequences with augmentation (crop, point mutations, small indels).
- **Ground truth** = (a) held-out reference sequences, (b) simulated mock communities with known
  composition, (c) held-out species that the model never sees (novelty test).
- **Real eDNA** (one public 12S dataset, 10–20 samples) is used to show the pipeline end to end and the
  CNN vs MMseqs2 agreement. It has no ground truth.
- **Uncertainty = threshold τ on calibrated max probability with rank fallback**, not an "Unknown" class.
  If species probability < τ, sum probabilities to genus; if < τ, to family; if < τ → `unresolved`.
  Default τ = 0.7 (tuned on validation data).
- **Diversity:** natural-log Shannon H' = −Σ p ln p; Simpson D = 1 − Σ p²; richness = number of taxa.
  Computed at **species** level. Hard mode: only ASVs with status `assigned` and rank `species`.
  Soft mode = expected diversity under the model's own uncertainty (CNN only). Richness = expected number of
  species present = Σ_j [1 − Π_i (1 − P(j | x_i))] over the ASVs i of the sample (assumes independent ASVs;
  a non-integer). Shannon and Simpson = mean over 200 seeded Monte Carlo draws in which every ASV is assigned
  wholly to one species sampled from P(j | x_i), diversity computed on read counts. (Shannon of the expected
  counts E[n_j] = Σ_i count_i · P(j | x_i) overestimates diversity and is not used.)
- **Calibration:** temperature scaling fitted on the validation split. Report ECE (15 bins).
- eDNA read counts are only a rough proxy for abundance (PCR bias). Say so wherever abundance is used.

## 3. Team, machines and deadline

| | Dev A — data and ML | Dev B — baselines and analysis |
|---|---|---|
| Machine | MacBook Pro M3 Pro, 18 GB RAM, ~296 GB free | MacBook Air M2 (fanless), 16 GB RAM, ~42 GB free |
| Runs | downloads, real-data processing, all CNN training, completeness runs | unit tests, small fixtures, MMseqs2/BLAST on small data |

- **Backend deadline: Sunday night.** Frontend Mon–Tue, report/demo Wed, submission Thursday.
- Dev B must never download raw sequencing data (disk). Dev B works on fixtures and on small files that
  Dev A commits to `shared_data/`.
- Training device: `torch.device("mps")` if available, else CPU. Must also run on CPU (for tests).
- Python 3.12 (pinned with `.python-version`), package manager `uv`. Run everything with `uv run`.
- macOS + Apple Silicon. If a Homebrew formula fails, fall back to `micromamba` + bioconda.

## 4. Repo layout and ownership

Only the owner edits a directory. Shared files change only in small PRs that both approve.

```
edna-biodiversity/
  AI_CONTEXT.md  TASK_PROMPTS.md  README.md  pyproject.toml  .python-version   # shared
  docs/TASK_BOARD.md         # each dev edits only their own section
  data/                      # gitignored: raw, processed, reference, runs
  shared_data/               # tracked, small (<20 MB) contract-format files for the other dev
  src/
    __init__.py
    reference/     # Dev A: build reference DB, taxonomy, split
    ingest/        # Dev A: real eDNA → ASVs (shell + python)
    models/        # Dev A: encoding, CNN, training, calibration, classify
    uncertainty/   # Dev A: UMAP + HDBSCAN novelty
    simulate/      # Dev B: synthetic reference + mock communities
    baseline/      # Dev B: MMseqs2 + BLAST classify
    diversity/     # Dev B: richness, Shannon, Simpson
    evaluation/    # Dev B: accuracy/P/R/F1/ECE per rank
    experiments/   # Dev B: reference-completeness harness (Dev A runs it on the M3 Pro)
    pipeline/      # Dev B: run_pipeline entry point
    api/           # Dev A: FastAPI server, upload pipeline, reports (docs/API_CONTRACT.md)
    species_info/  # Dev A: GBIF / WoRMS / Wikipedia lookups, cache in shared_data/species_cache
  frontend/        # Dev A: React + TypeScript web app (Vite), talks only to the API
  scripts/figures/ # Dev B: figure scripts (matplotlib, read only from data/runs)
  scripts/dev.sh   # starts API (:8000) + frontend (:3000)
  tests/           # each dev writes tests for their own modules; tests/fixtures/ generated by T20
```

Code runs from the repo root as modules: `uv run python -m src.models.train --help`.
`pyproject.toml` contains `[tool.pytest.ini_options] pythonpath = ["."]`.

## 5. File contracts (frozen)

All tables are **tab-separated with a header row**, UTF-8, `\n` line endings. FASTA is unwrapped (one
sequence line), uppercase ACGTN. Missing values are empty strings.

A **reference directory** (`reference_dir`) contains:

| File | Columns / content |
|---|---|
| `reference.fasta` | `>accession` then the MiFish insert (primers removed), 140–220 bp |
| `reference_taxonomy.tsv` | `accession, species, genus, family, order, class` |
| `split.tsv` | `accession, split` where split ∈ `train, val, test, heldout` |
| `model/` | written by CNN training: `model.pt`, `labels.json`, `temperature.json`, `config.json` |
| `mmseqs/`, `blast/` | databases cached by the baselines (created on first use) |

`species` is the binomial with a space (`Thunnus albacares`). Sequences are unique within the file
(identical sequences from the same species are collapsed; identical sequences from different species are
dropped and logged).

A **sample set** contains:

| File | Columns / content |
|---|---|
| `asv.fasta` | `>asv_id` then sequence |
| `asv_table.tsv` | `asv_id, sample_id, read_count` (long format, only rows with read_count > 0) |
| `samples.tsv` | `sample_id, latitude, longitude, date, depth_m, dataset` (date = ISO `YYYY-MM-DD`) |
| `truth.tsv` (simulated only) | `asv_id, species, genus, family, in_reference` (`in_reference` = `true/false`) |

Outputs:

| File | Columns |
|---|---|
| `predictions.tsv` | `asv_id, method, predicted_taxon, rank, confidence, status, cluster_id` |
| `probabilities.parquet` | `asv_id, taxon, prob` (CNN only, species level, rows with prob ≥ 1e-4) |
| `diversity.tsv` | `sample_id, method, mode, richness, shannon, simpson` (richness is an integer for `hard`, may be non-integer for `soft`) |
| `metrics.tsv` | `method, rank, subset, n, accuracy, precision, recall, f1, ece` |

Allowed values:
- `method` ∈ `cnn, cnn_verified, mmseqs2, blast, truth`
- `rank` ∈ `species, genus, family, unresolved`
- `status` ∈ `assigned, low_confidence, unresolved`. `assigned` = species-level call with confidence ≥ τ;
  `low_confidence` = assigned only at genus or family; `unresolved` = nothing ≥ τ (predicted_taxon empty,
  rank `unresolved`).
- `confidence` ∈ [0, 1] = probability of the reported taxon at the reported rank (baselines: percent
  identity / 100). Confidence for unresolved rows = best family-level probability (CNN) or best
  identity/100 (baselines); evaluation ignores it.
- `cluster_id`: integer from novelty clustering, empty if not clustered, `-1` = HDBSCAN noise.
- `cnn_verified` = the CNN call with each species call kept only if the ASV aligns to a reference sequence of that species (identity >= `verify_identity` in `model/config.json`, coverage >= 0.9); otherwise genus/family fallback as in `cnn`. Written by `src/models/verify.py`.
- `mode` ∈ `hard, soft` (`soft` only for `cnn`; `truth` uses `hard`).
- `subset` ∈ `known, novel, all` (`known` = species in reference, `novel` = not in reference).

## 6. Python interfaces (frozen)

```python
# every classifier (src/models/classify.py, src/baseline/mmseqs.py, src/baseline/blast.py)
def classify(asv_fasta: Path, reference_dir: Path, out_dir: Path, tau: float = 0.7) -> Path:
    """Writes out_dir/predictions.tsv (and probabilities.parquet for CNN). Returns predictions path."""

# src/models/train.py
def train(reference_dir: Path, seed: int = 0, epochs: int = 30) -> Path:
    """Trains on split==train, calibrates on split==val, writes reference_dir/model/. Returns that dir."""

# src/diversity/metrics.py
def compute_diversity(asv_table: Path, predictions: Path, out_path: Path,
                      probabilities: Path | None = None, seed: int = 0, n_draws: int = 200) -> Path
    # seed / n_draws: Monte Carlo for soft-mode Shannon and Simpson only (optional, backward compatible)

# src/evaluation/metrics.py
def evaluate(predictions: Path, truth: Path, reference_taxonomy: Path, out_path: Path,
             probabilities: Path | None = None) -> Path
    # probabilities (optional, backward compatible): ECE row over all known ASVs with the top species
    # probability; default = species-rank calls only

# src/uncertainty/novelty.py
def cluster_unresolved(asv_fasta: Path, predictions: Path, reference_dir: Path,
                       out_dir: Path) -> Path   # rewrites predictions with cluster_id filled

# src/experiments/subset_reference.py
def subset_reference(reference_dir: Path, remove_fraction: float, seed: int, out_dir: Path) -> Path
```

Every module also has a `__main__` CLI with `argparse` exposing the same arguments.

## 7. Coding rules

- Python 3.12, type hints, `pathlib.Path`, `pandas` for tables, `logging` instead of print.
- Read/write only through the contract files. No hidden global state, no hard-coded absolute paths.
- Seed everything (`random`, `numpy`, `torch`) from a `seed` argument.
- Tests with `pytest`, run on CPU in < 60 s total per module, never touch the network or `data/`.
  Use `tests/fixtures/` (generated by `src/simulate`) or tiny in-test data.
- External tools (`mmseqs`, `blastn`, `vsearch`, `fastp`, `cutadapt`) are called with `subprocess.run(...,
  check=True)` and their absence must give a clear error message.
- Never invent dataset accessions, DOIs or numbers. If you need one, say it must be looked up.
- Keep each PR to one task. Commit message: `feat(Txx): ...`.

## 8. How AIs are used

- One AI implements a task. The CNN (T12, T13), novelty (T30) and evaluation (T24) diffs are reviewed
  in the coordinator chat (the one Claude chat that has full project context) before merging.
- When you finish, output: files changed, how to run, tests run, known limitations.
