#!/usr/bin/env bash
# Diagnostic only. Run in a clean Railway job, never as a submission command.
set -euo pipefail
cd "$(dirname "$0")/.."
: "${RUN_ID:?Railway run required}"
test ! -s logs/runs.jsonl
export SEARCH_BUDGET_SCALE=0.025 AGENT_OFF='' OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
python tools/build_card_table.py
python tools/battery_observer.py
python tools/v11_bundle.py check --folder dist/battery-observer
for seed in 11511 11512; do
    python tools/run_matches.py dist/battery-observer agent -n 24 --workers 4 \
        --seed "$seed" --engine-seed "$seed" --replays all
done
python tools/reply_calibration.py logs/runs.jsonl
