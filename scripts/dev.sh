#!/usr/bin/env bash
# Start the web app: API on :8000 and the frontend on :3000. Ctrl-C stops both.
set -euo pipefail
cd "$(dirname "$0")/.."

if [ ! -d frontend/node_modules ]; then
  (cd frontend && npm install)
fi

scripts/run_backend.sh &
backend=$!
trap 'kill "$backend" 2>/dev/null' EXIT

cd frontend && VITE_API_URL="${VITE_API_URL:-http://localhost:8000}" npm run dev
