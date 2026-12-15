#!/usr/bin/env bash
# Set up the cabt engine for this machine in data/local/cg (git-ignored), for local matches.
# Linux (Docker, Railway): copies the sample's cg/ with the official libcg.so; no compiling.
# macOS: compiles the engine, because the sample only ships an Apple Silicon libcg.dylib.
# Submissions still use the official Linux libcg.so from the sample (see build_submission.sh).
set -euo pipefail
cd "$(dirname "$0")/.."

SRC="data/ptcg_engine_playground/ptcgProgram 22"
SAMPLE="data/sample_submission/sample_submission/sample_submission"
OUT="data/local"

if [[ "$(uname -s)" == "Linux" ]]; then
  [[ -f "$SAMPLE/cg/libcg.so" ]] || { echo "Sample engine not found. Run ./scripts/download_data.sh first."; exit 1; }
  rm -rf "$OUT/cg"
  mkdir -p "$OUT"
  cp -R "$SAMPLE/cg" "$OUT/cg"
  cp "$SAMPLE/deck.csv" "$OUT/"
  echo "Engine ready in $OUT/cg (official Linux libcg.so)"
  # Seeded games for local evals (run_matches.py --engine-seed): a std::random_device shim,
  # never part of a submission. Skipped when there is no C compiler.
  if command -v gcc >/dev/null; then
    gcc -O2 -shared -fPIC -o "$OUT/rd_shim.so" tools/engine_seed/rd_shim.c
    echo "Engine seed shim ready in $OUT/rd_shim.so"
  fi
  exit 0
fi

[[ -f "$SRC/Export.cpp" ]] || { echo "Engine source not found. Run ./scripts/download_data.sh first."; exit 1; }

mkdir -p "$OUT/cg" data/build
echo "Compiling engine (about 30s)..."
clang++ -std=c++20 -O2 -shared -fPIC -w -o data/build/libcg.dylib "$SRC/Export.cpp"
cp "$SAMPLE"/cg/*.py "$OUT/cg/"
cp data/build/libcg.dylib "$OUT/cg/"
cp "$SAMPLE/deck.csv" "$OUT/"
echo "Engine ready in $OUT/cg"
