#!/usr/bin/env bash
# Pack the submission into dist/submission.tar.gz:
#   main.py, deck.csv and helper modules from agent/  (our code, in git)
#   cg/ engine package from the official sample       (licensed, never in git)
set -euo pipefail
cd "$(dirname "$0")/.."

SAMPLE="data/sample_submission/sample_submission/sample_submission"

for f in agent/main.py agent/deck.csv; do
  [[ -f "$f" ]] || { echo "Missing $f"; exit 1; }
done
[[ -d "$SAMPLE/cg" ]] || { echo "Missing $SAMPLE/cg. Run ./scripts/download_data.sh first."; exit 1; }

STAGE="$(mktemp -d)"
trap 'rm -rf "$STAGE"' EXIT

rsync -a --exclude='__pycache__' --exclude='*.pyc' agent/ "$STAGE/"
mkdir -p "$STAGE/cg"
# Kaggle runs Linux: ship the .py wrappers and the Linux libraries only.
cp "$SAMPLE"/cg/*.py "$STAGE/cg/"
cp "$SAMPLE/cg/libcg.so" "$SAMPLE/cg/libcg-arm64.so" "$STAGE/cg/"

DECK_LINES=$(grep -c . "$STAGE/deck.csv")
[[ "$DECK_LINES" -eq 60 ]] || { echo "deck.csv has $DECK_LINES cards, expected 60"; exit 1; }

mkdir -p dist
tar -czf dist/submission.tar.gz -C "$STAGE" .
echo "Built dist/submission.tar.gz ($(du -h dist/submission.tar.gz | cut -f1)):"
tar -tzf dist/submission.tar.gz | sort
