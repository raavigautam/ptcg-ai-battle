#!/usr/bin/env bash
# Upload what a run has made so far (logs/, reports/) to the bucket, now. Call it from a run script
# right after a step whose output must survive the run being stopped (trained weights, a report).
# No-op outside a Railway run with a bucket; never fails the caller.
if [[ -n "${S3_BUCKET:-}" && -n "${RUN_ID:-}" ]]; then
  timeout 300 python railway/upload_results.py checkpoint "$RUN_ID" || echo "Checkpoint failed (the run goes on)."
fi
exit 0
