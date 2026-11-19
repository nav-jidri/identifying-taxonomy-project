# Identifying Taxonomy and Assessing Biodiversity in Oceans from eDNA

## Quickstart

### Prerequisites (macOS)

```bash
brew install fastp cutadapt vsearch mmseqs2 blast seqkit sratoolkit
```

### Python environment (uv)

```bash
# Install uv if you don't have it
echo "Check https://github.com/astral-sh/uv for installation instructions"

# Synchronize dependencies
uv sync

# Run tests
uv run pytest
```

### Git workflow

- **Develop branch**: `develop` is the integration branch.
- **Feature branches**: `feat/T##-short-name` (e.g., `feat/T20-make-fixture`).
- **Commit messages**: `feat(T##): short summary`.

### Run the web app

Needs Node.js 18+ for the frontend, plus the Python setup above.

```bash
scripts/dev.sh
```

This starts the API on http://localhost:8000 and the frontend on http://localhost:3000 (Ctrl-C stops both).
Open http://localhost:3000 and upload a FASTA file (optionally a read-counts table and a sample-locations sheet).
The upload runs the full pipeline and every page is computed from the result. To run the two halves separately:

```bash
scripts/run_backend.sh            # API on :8000
cd frontend && npm run dev        # frontend on :3000
```

The API only accepts browser requests from ports 3000 and 5173 (`src/api/server.py`).

### Project layout

```
frontend/          React + TypeScript web app (Vite); reads everything from the API
src/
  api/             FastAPI server, upload pipeline, PDF/CSV reports (contract: docs/API_CONTRACT.md)
  species_info/    GBIF, WoRMS and Wikipedia lookups, cached in shared_data/species_cache
  reference/       reference database, taxonomy, split
  ingest/          real eDNA reads -> ASVs
  models/          encoding, CNN, training, calibration, classify, verify
  uncertainty/     UMAP + HDBSCAN novelty clustering
  simulate/        synthetic reference and mock communities
  baseline/        MMseqs2 and BLAST classifiers
  diversity/       richness, Shannon, Simpson
  evaluation/      accuracy, precision, recall, F1, ECE
  experiments/     reference-completeness experiment
  pipeline/        run_pipeline entry point
  utils/           device and seeding helpers
scripts/           dev.sh, run_backend.sh, figures/
tests/             pytest suite
docs/              task board, API contract, development log, results
shared_data/       small shared outputs: reference, models, runs, species cache, API snapshot
data/              large local files (not in git)
```
