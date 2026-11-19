#!/usr/bin/env bash
# Start the API on :8000. SPECIES_INFO_MODE=cache_only keeps species info offline.
cd "$(dirname "$0")/.." && exec uv run uvicorn src.api.server:app --port 8000
