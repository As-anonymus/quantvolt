#!/usr/bin/env bash
# Try the terminal with invented companies and prices: no accounts, no downloads. Opens on http://localhost:8001
set -euo pipefail
cd "$(dirname "$0")/.."
export QT_DEMO=true QT_DATA_DIR="${QT_DATA_DIR:-$PWD/demo-data}" QT_PORT="${QT_PORT:-8001}"
exec ./scripts/start.sh
