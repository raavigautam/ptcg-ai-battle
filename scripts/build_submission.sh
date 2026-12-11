#!/usr/bin/env bash
# Pack agent/ into dist/submission.tar.gz with main.py and deck.csv at the root.
set -euo pipefail
cd "$(dirname "$0")/.."

for f in agent/main.py agent/deck.csv; do
  [[ -f "$f" ]] || { echo "Missing $f (copy the sample from data/ first)"; exit 1; }
done

mkdir -p dist
tar --exclude='__pycache__' --exclude='*.pyc' -czf dist/submission.tar.gz -C agent .
echo "Built dist/submission.tar.gz:"
tar -tzf dist/submission.tar.gz
