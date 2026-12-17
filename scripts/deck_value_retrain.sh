#!/usr/bin/env bash
# Retrain the search's leaf value model on one deck's positions only, compare it with the base
# agent's model on the same held-out states, and A/B it (seeded, paired) against the base and any
# other agents playing the same deck. Railway only (Kaggle token, bucket keys, data/). Env overrides:
#   ANCHORS (96,756; '|' separates groups, a seat is kept if its deck holds every id of any group)
#   DAYS (7)  TOP (0.5)  BUCKET (3000)  N (200)  SCALE (0.3)  FEATURE_GROUPS (g1,g4)
#   BASE (agents/v9): the agent whose value weights are replaced (candidate = BASE + new weights)
#   OPPS (BASE): space-separated agents the candidate plays, N paired matches each
#   REF: "A B" plays A vs B on the same seeds as a reference (e.g. "agents/v8 agents/v7")
#   REPORT_ANCHORS: held-out metrics per deck, 'name=id,id;name=id'
#   FROM_RUN=<run id>: reuse that run's extracted data instead of extracting again
# (not GROUPS: bash's own GROUPS array would replace it with the user's group id)
set -euo pipefail
ANCHORS=${ANCHORS:-96,756}; DAYS=${DAYS:-7}; TOP=${TOP:-0.5}; BUCKET=${BUCKET:-3000}
N=${N:-200}; SCALE=${SCALE:-0.3}; FEATURE_GROUPS=${FEATURE_GROUPS:-g1,g4}; NAME=deck_value
BASE=${BASE:-agents/v9}; OPPS=${OPPS:-$BASE}; REF=${REF:-}; REPORT_ANCHORS=${REPORT_ANCHORS:-}

python tools/build_card_table.py
if [[ -n "${FROM_RUN:-}" ]]; then
  python tools/fetch_runs.py get "$FROM_RUN" logs
  DATA="runs/$FROM_RUN/logs/value_data/$NAME.npz"
else
  python tools/extract_value_features.py --whole-day --days "$DAYS" --episodes 100000 --top-frac "$TOP" \
    --bucket-games "$BUCKET" --anchors "$ANCHORS" --name "$NAME" --max-minutes 90
  DATA="logs/value_data/$NAME.npz"
  ./scripts/checkpoint.sh  # bank the extracted data
fi
REPORT_ARGS=()
[[ -n "$REPORT_ANCHORS" ]] && REPORT_ARGS=(--report-anchors "$REPORT_ANCHORS")
python tools/train_value_model.py "$DATA" --groups "$FEATURE_GROUPS" --baseline "$BASE/value_weights.npz" \
  "${REPORT_ARGS[@]}"
./scripts/checkpoint.sh  # bank the weights and report before the long A/Bs

# candidate: BASE with the deck-specific value model
CAND=/tmp/deckvalue_candidate
rm -rf "$CAND" && cp -r "$BASE" "$CAND"
cp reports/artifacts/value_weights.npz "$CAND/value_weights.npz"
# every agent with a value model needs the card table, or it silently plays v7's heuristic
for d in "$CAND" $OPPS $REF; do
  [[ -d "$d" && -f "$d/value_weights.npz" ]] && cp agent/card_table.json "$d/"
done
seed=10
for opp in $OPPS; do
  echo "=== A/B: candidate vs $opp ($N paired, scale $SCALE, seed $seed)"
  SEARCH_BUDGET_SCALE="$SCALE" python tools/run_matches.py "$CAND" "$opp" -n "$N" --workers 0 \
    --seed "$seed" --engine-seed "$seed" --replays all
done
if [[ -n "$REF" ]]; then
  read -r ref_a ref_b <<<"$REF"
  echo "=== Reference: $ref_a vs $ref_b ($N paired, scale $SCALE, seed $seed)"
  SEARCH_BUDGET_SCALE="$SCALE" python tools/run_matches.py "$ref_a" "$ref_b" -n "$N" --workers 0 \
    --seed "$seed" --engine-seed "$seed" --replays all
fi
echo "=== candidate vs first (100)"
SEARCH_BUDGET_SCALE="$SCALE" python tools/run_matches.py "$CAND" first -n 100 --workers 0 --seed 11 --replays all
