#!/usr/bin/env bash
# v11 step 4 (docs/strategy/v11.md 4.4-4.5): measure the whole-turn search before budgets are fixed.
# Plays tools/turn_search_dev (v9's policy + agent/turn_search.py, eval only) against OPP, logs every
# decision of ours, and prints tools/turn_search_report.py: decisions and searches per game, cost per
# world and leaf, branching, how often the search changed the policy's move, errors, game time.
# Railway only (card data). Env overrides:
#   N (10 matches)  OPP (agents/v9)  SCALE (0.3: SEARCH_BUDGET_SCALE)  SEED (1)
#   MOVE_MODELS_RUN (a run id whose reports/artifacts/move_models step 3a banked; unset = generic replies)
set -euo pipefail
cd "$(dirname "$0")/.."
N=${N:-10}; OPP=${OPP:-agents/v9}; SCALE=${SCALE:-0.3}; SEED=${SEED:-1}

python tools/build_card_table.py
cp agent/card_table.json agents/v9/
[[ "$OPP" != agents/v9 && -d "$OPP" ]] && cp agent/card_table.json "$OPP/"
if [[ -n "${MOVE_MODELS_RUN:-}" ]]; then
  python tools/fetch_runs.py get "$MOVE_MODELS_RUN" reports/artifacts/move_models
  export MOVE_MODELS="$PWD/runs/$MOVE_MODELS_RUN/reports/artifacts/move_models"
  test -f "$MOVE_MODELS/index.json" || { echo "no move models in run $MOVE_MODELS_RUN"; exit 1; }
fi

DEV=$(mktemp -d)/ts_dev
mkdir -p "$DEV"
cp agents/v9/* "$DEV/"
cp agents/v9/main.py "$DEV/v9_main.py"
cp tools/turn_search_dev/main.py "$DEV/main.py"
cp agent/turn_search.py "$DEV/"
mkdir -p logs
export SEARCH_SMOKE_LOG="$PWD/logs/turn_search.jsonl" SEARCH_BUDGET_SCALE="$SCALE" REPO_ROOT="$PWD"
rm -f "$SEARCH_SMOKE_LOG"

python tools/run_matches.py "$DEV" "$OPP" -n "$N" --workers 0 --seed "$SEED" --engine-seed "$SEED" --replays all
python tools/turn_search_report.py "$SEARCH_SMOKE_LOG" | tee logs/turn_search_report.txt
mkdir -p reports/artifacts && cp logs/turn_search_report.txt reports/artifacts/turn_search_report.txt
scripts/checkpoint.sh
