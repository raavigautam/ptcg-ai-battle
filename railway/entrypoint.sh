#!/usr/bin/env bash
# Railway run: download competition data, set up the engine, run $RUN_CMD, exit.
#   RUN_CMD     e.g. "python tools/run_matches.py agent first -n 2000 --workers 0"
#   KAGGLE_USERNAME, KAGGLE_KEY   Kaggle API credentials (or KAGGLE_API_TOKEN)
#   S3_ENDPOINT, S3_BUCKET, S3_ACCESS_KEY_ID, S3_SECRET_ACCESS_KEY   the Railway bucket;
#               when set, logs/ and replays/ are uploaded to runs/<run id>/ at the end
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
RUN_ID="$(date -u +%Y%m%d-%H%M%S)_${RAILWAY_DEPLOYMENT_ID:-local}"
RUN_ID="${RUN_ID:0:32}"
echo "Run id: $RUN_ID"
echo "Running: $RUN_CMD"
mkdir -p logs
status=0
bash -c "$RUN_CMD" 2>&1 | tee logs/console.log || status=$?

if [[ -f logs/runs.jsonl ]]; then
  echo "Summary (logs/runs.jsonl):"
  cat logs/runs.jsonl
fi
if [[ -n "${S3_BUCKET:-}" ]]; then
  if ! python railway/upload_results.py "$RUN_ID"; then
    echo "Upload failed."
    if [[ "$status" -eq 0 ]]; then status=1; fi
  fi
else
  echo "S3_BUCKET not set: results not uploaded."
fi
echo "Run finished with exit code $status."
exit "$status"
