#!/usr/bin/env bash
# Railway run: get competition data, set up the engine, run $RUN_CMD, upload results, exit.
# On Railway, data/ is a persistent volume: the data is downloaded once and reused.
#   RUN_CMD     e.g. "python tools/run_matches.py agent first -n 2000 --workers 0"
#   KAGGLE_USERNAME, KAGGLE_KEY   Kaggle API credentials (or KAGGLE_API_TOKEN)
#   REFRESH_DATA=1   wipe data/ and download again (after Kaggle updates the data)
#   S3_ENDPOINT, S3_BUCKET, S3_ACCESS_KEY_ID, S3_SECRET_ACCESS_KEY   the Railway bucket;
#               when set, the bucket is checked before the run (exit 3 if unreachable) and
#               logs/ and reports/ are checkpointed every CHECKPOINT_MIN (10) minutes and on stop;
#               logs/, replays/ and reports/ are uploaded to runs/<run id>/ at the end
# Credentials are only checked for presence, never printed. No `set -x` here: it would echo them.
set -euo pipefail
cd "$(dirname "$0")/.."

[[ -n "${RUN_CMD:-}" ]] || { echo "RUN_CMD is not set: nothing to run."; exit 2; }

SAMPLE="data/sample_submission/sample_submission/sample_submission"
STAMP="data/.downloaded_at"
if [[ "${REFRESH_DATA:-}" == "1" ]]; then
  echo "REFRESH_DATA=1: removing the stored competition data."
  find data -mindepth 1 -maxdepth 1 ! -name lost+found ! -name .gitkeep -exec rm -rf {} +
fi
if [[ -f "$SAMPLE/cg/libcg.so" && -f "$STAMP" ]]; then
  echo "Using stored competition data, downloaded $(cat "$STAMP")."
else
  if [[ -z "${KAGGLE_API_TOKEN:-}" && ( -z "${KAGGLE_USERNAME:-}" || -z "${KAGGLE_KEY:-}" ) ]]; then
    echo "Set KAGGLE_API_TOKEN (or KAGGLE_USERNAME and KAGGLE_KEY) to download competition data."
    exit 2
  fi
  ./scripts/download_data.sh >/dev/null
  date -u +%Y-%m-%dT%H:%M:%SZ > "$STAMP"
  echo "Competition data downloaded $(cat "$STAMP")."
fi
./scripts/build_engine.sh

if [[ -n "${S3_BUCKET:-}" ]]; then
  timeout 120 python railway/upload_results.py check || { echo "Fix the bucket variables (S3_*) or unset S3_BUCKET to run without uploading."; exit 3; }
fi

echo "CPUs available: $(python -c 'import sys; sys.path.insert(0, "tools"); import run_matches as r; print(r.available_cpus())')"
RUN_ID="$(date -u +%Y%m%d-%H%M%S)_${RAILWAY_DEPLOYMENT_ID:-local}"
RUN_ID="${RUN_ID:0:32}"
export RUN_ID  # tools label their outputs with it (e.g. tools/gemini_record.py)
echo "Run id: $RUN_ID"
SECONDS=0
mkdir -p logs
status=0

# Checkpoints: logs/ and reports/ (weights, reports, data) go to the bucket every CHECKPOINT_MIN
# minutes while RUN_CMD runs, and once more if the container is stopped (a new deployment replaces
# this one with SIGTERM), so a stopped run keeps what it had made. Scripts also call
# `python railway/upload_results.py checkpoint "$RUN_ID"` right after an important step.
checkpoint_pid=""
if [[ -n "${S3_BUCKET:-}" ]]; then
  ( while sleep "$(( ${CHECKPOINT_MIN:-10} * 60 ))"; do
      timeout 600 python railway/upload_results.py checkpoint "$RUN_ID" || echo "Checkpoint failed (will retry)."
    done ) &
  checkpoint_pid=$!
  on_stop() {
    echo "Stopping: uploading a last checkpoint."
    kill "$checkpoint_pid" 2>/dev/null || true
    [[ -n "${run_pid:-}" ]] && kill -TERM -- "-$run_pid" 2>/dev/null || true
    timeout 10 python railway/run_report.py 143 "$SECONDS" || true
    timeout 60 python railway/upload_results.py checkpoint "$RUN_ID" || true
    exit 143
  }
  trap on_stop TERM INT
fi
# RUN_CMD runs in its own process group (setsid), and we wait for it, not for tee: if a step is
# killed (out of memory), worker processes it started can outlive it and keep the output pipe open,
# so waiting on tee hung a run for 3 hours (2026-12-17). Leftovers are killed once RUN_CMD ends.
setsid bash -c "$RUN_CMD" > >(tee logs/console.log) 2>&1 &
run_pid=$!
wait "$run_pid" || status=$?
kill -KILL -- "-$run_pid" 2>/dev/null || true
if [[ -n "$checkpoint_pid" ]]; then kill "$checkpoint_pid" 2>/dev/null || true; fi
trap - TERM INT

# Replay viewer pages for every replay folder this run wrote (a failure here never fails the run).
for d in replays/*/; do
  [[ -d "$d" ]] || continue
  timeout 900 python tools/replay_pages.py "$d" || echo "Replay pages failed for $d (run results are unaffected)."
done

timeout 60 python railway/run_report.py "$status" "$SECONDS" || echo "Report unavailable. Check raw artifacts."
if [[ -n "${S3_BUCKET:-}" ]]; then
  if ! timeout 1200 python railway/upload_results.py upload "$RUN_ID"; then
    echo "Upload failed."
    if [[ "$status" -eq 0 ]]; then status=1; fi
  fi
else
  echo "S3_BUCKET not set: results not uploaded."
fi
echo "Run finished with exit code $status."
exit "$status"
