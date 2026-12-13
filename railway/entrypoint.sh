#!/usr/bin/env bash
# Railway run: download competition data, set up the engine, run $RUN_CMD, exit.
#   RUN_CMD     e.g. "python tools/run_matches.py agent first -n 2000 --workers 0"
#   KAGGLE_USERNAME, KAGGLE_KEY   Kaggle API credentials (or KAGGLE_API_TOKEN)
# Credentials are only checked for presence, never printed. No `set -x` here: it would echo them.
set -euo pipefail
cd "$(dirname "$0")/.."

[[ -n "${RUN_CMD:-}" ]] || { echo "RUN_CMD is not set: nothing to run."; exit 2; }

SAMPLE="data/sample_submission/sample_submission/sample_submission"
if [[ -f "$SAMPLE/cg/libcg.so" ]]; then
  echo "Competition data already present, skipping download."
else
  if [[ -z "${KAGGLE_API_TOKEN:-}" && ( -z "${KAGGLE_USERNAME:-}" || -z "${KAGGLE_KEY:-}" ) ]]; then
    echo "Set KAGGLE_USERNAME and KAGGLE_KEY (or KAGGLE_API_TOKEN) to download competition data."
    exit 2
  fi
  ./scripts/download_data.sh >/dev/null
  echo "Competition data downloaded."
fi
./scripts/build_engine.sh

echo "CPUs available: $(python -c 'import sys; sys.path.insert(0, "tools"); import run_matches as r; print(r.available_cpus())')"
echo "Running: $RUN_CMD"
status=0
bash -c "$RUN_CMD" || status=$?

if [[ -f logs/runs.jsonl ]]; then
  echo "Summary (logs/runs.jsonl):"
  cat logs/runs.jsonl
fi
echo "Run finished with exit code $status."
exit "$status"
