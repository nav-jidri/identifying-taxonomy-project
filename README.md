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

### Project layout

(See repository tree for detailed structure.)
