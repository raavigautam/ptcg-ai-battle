#!/usr/bin/env bash
# v11 step 1 (docs/strategy/v11.md, sections 6 and 8; owner 2026-12-17: leaderboard data only):
# the measurement layer on top players' games from the daily leaderboard datasets.
#   tools/daily_turns.py   newest DAYS daily datasets, top TOP_FRAC by avg_score, EPISODES in total,
#                          rebuilt as replays (both seats top players), search_begin_input kept if present
#   tools/turn_regret.py   gap to top players + the chain's simulated predictions (engine; only if the
#                          replays carry search_begin_input; generic rollouts from agent/search_core.py)
#   tools/turn_metrics.py  every turn labelled: attack, prizes over 2 turns, judge win chance (calibration,
#                          AUC per phase, turn gain), non-prize endings and their risk flags, loop diagnostics
# Report in the log and reports/artifacts/turn_metrics_daily.json (no card names).
# Railway only (Kaggle token, card data). Env overrides:
#   DATE (2026-12-16: the day measured, held out from step 3a's models; empty = newest DAYS after SKIP_DAYS)
#   DAYS (1)  SKIP_DAYS (0)  EPISODES (200)  TOP_FRAC (0.3)  JUDGE (agents/v8: trained on earlier days)
#   MOVE_MODELS (empty: generic rollouts; a step 3a move-model dir with index.json: both sides play their deck's
#     model, tools/move_policy.py, for the comparison against the generic baseline)
#   MOVE_MODELS_RUN (a run id: fetch that run's reports/artifacts/move_models from the bucket and use it as
#     MOVE_MODELS; needs the bucket keys, i.e. a Railway run)  REGRET_GAMES (150; 0 = skip)  WORLDS (16)  K (10)  TURNS (4 per seat per game)
set -euo pipefail
cd "$(dirname "$0")/.."
DATE=${DATE-2026-12-16}; DAYS=${DAYS:-1}; SKIP_DAYS=${SKIP_DAYS:-0}; EPISODES=${EPISODES:-200}; TOP_FRAC=${TOP_FRAC:-0.3}
JUDGE=${JUDGE:-agents/v8}; REGRET_GAMES=${REGRET_GAMES:-150}; WORLDS=${WORLDS:-16}; K=${K:-10}; TURNS=${TURNS:-4}; MOVE_MODELS=${MOVE_MODELS:-}
MOVE_MODELS_RUN=${MOVE_MODELS_RUN:-}
if [[ -n "$MOVE_MODELS_RUN" ]]; then
  python tools/fetch_runs.py get "$MOVE_MODELS_RUN" reports/artifacts/move_models
  MOVE_MODELS="runs/$MOVE_MODELS_RUN/reports/artifacts/move_models"
  [[ -f "$MOVE_MODELS/index.json" ]] || { echo "no move models in run $MOVE_MODELS_RUN ($MOVE_MODELS/index.json missing)"; exit 1; }
fi
TAG=$([[ -n "$MOVE_MODELS" ]] && echo daily-top-move || echo daily-top)
OUT=replays/daily-top

python tools/build_card_table.py
cp agent/card_table.json "$JUDGE/"
python tools/daily_turns.py --days "$DAYS" --skip-days "$SKIP_DAYS" --date "$DATE" --episodes "$EPISODES" \
  --top-frac "$TOP_FRAC" --out "$OUT"
./scripts/checkpoint.sh
if [[ "$REGRET_GAMES" != "0" ]]; then
  python tools/turn_regret.py "$OUT" --judge "$JUDGE" --policy generic --core agent --workers 0 \
    --worlds "$WORLDS" --k "$K" --turns-per-game "$TURNS" --max-games "$REGRET_GAMES" \
    ${MOVE_MODELS:+--move-models "$MOVE_MODELS"} --out "logs/turn_regret/$TAG.jsonl" \
    || echo "turn_regret failed (the run goes on)"
  ./scripts/checkpoint.sh
fi
python tools/turn_metrics.py "$OUT" --value-agent "$JUDGE" --card-table agent/card_table.json \
  --regret "logs/turn_regret/$TAG.jsonl" --out logs/turn_metrics --json "reports/artifacts/turn_metrics_$TAG.json"
