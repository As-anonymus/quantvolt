#!/usr/bin/env bash
# Install what is missing, build the interface if needed, and start the terminal on http://localhost:8000
set -euo pipefail
cd "$(dirname "$0")/.."
command -v uv >/dev/null || { echo "Install uv first: https://docs.astral.sh/uv/"; exit 1; }
command -v npm >/dev/null || { echo "Install Node.js 22 or newer first: https://nodejs.org/"; exit 1; }
(cd backend && uv sync -q --no-dev --inexact)
if [ ! -d frontend/out ] || [ -n "$(find frontend/app frontend/components frontend/lib frontend/views frontend/package.json -newer frontend/out/index.html -print -quit)" ]; then
  (cd frontend && { [ -d node_modules ] || npm ci --no-fund --no-audit; } && npm run build)
fi
echo "QuantVolt is starting at http://localhost:${QT_PORT:-8000} (Ctrl+C to stop)"
cd backend && PYTHONPATH=. exec uv run --no-sync python -m qt.serve
