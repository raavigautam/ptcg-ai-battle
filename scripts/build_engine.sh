#!/usr/bin/env bash
# Build the cabt engine for this machine into data/local/cg (git-ignored), for local matches.
# Needed on Intel Macs: the sample only ships an Apple Silicon libcg.dylib.
# Submissions still use the official Linux libcg.so from the sample (see build_submission.sh).
set -euo pipefail
cd "$(dirname "$0")/.."

SRC="data/ptcg_engine_playground/ptcgProgram 22"
SAMPLE="data/sample_submission/sample_submission/sample_submission"
OUT="data/local"

[[ -f "$SRC/Export.cpp" ]] || { echo "Engine source not found. Run ./scripts/download_data.sh first."; exit 1; }

mkdir -p "$OUT/cg" data/build
echo "Compiling engine (about 30s)..."
clang++ -std=c++20 -O2 -shared -fPIC -w -o data/build/libcg.dylib "$SRC/Export.cpp"
cp "$SAMPLE"/cg/*.py "$OUT/cg/"
cp data/build/libcg.dylib "$OUT/cg/"
cp "$SAMPLE/deck.csv" "$OUT/"
echo "Engine ready in $OUT/cg"
