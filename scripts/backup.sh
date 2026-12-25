#!/usr/bin/env bash
# Consistent copy of the database and its encryption key; safe while the terminal runs. Keeps the newest 14.
set -euo pipefail
cd "$(dirname "$0")/.."
data="${QT_DATA_DIR:-data}"; dest="backups/$(date +%Y%m%d-%H%M%S)"
mkdir -p "$dest"; chmod 700 backups "$dest"
sqlite3 "$data/quant.db" ".backup '$dest/quant.db'"
[ -f "$data/secret.key" ] && cp -p "$data/secret.key" "$dest/"
ls -1d backups/2* | sort -r | tail -n +15 | while read -r old; do rm -r "$old"; done
echo "Saved $dest"
