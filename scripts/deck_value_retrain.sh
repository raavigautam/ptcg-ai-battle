#!/usr/bin/env bash
# Retrain the search's leaf value model on our deck's positions only, compare it with the
# shipped model on the same held-out states, and A/B it against agents/v9 (same deck, seeded,
# paired). Railway only (Kaggle token, bucket keys, data/). Env overrides:
#   ANCHORS (96,756)  DAYS (7)  TOP (0.5)  BUCKET (3000)  N (200)  SCALE (0.3)  FEATURE_GROUPS (g1,g4)
#   FROM_RUN=<run id>: reuse that run's extracted data instead of extracting again
# (not GROUPS: bash's own GROUPS array would replace it with the user's group id)
set -euo pipefail
ANCHORS=${ANCHORS:-96,756}; DAYS=${DAYS:-7}; TOP=${TOP:-0.5}; BUCKET=${BUCKET:-3000}
N=${N:-200}; SCALE=${SCALE:-0.3}; FEATURE_GROUPS=${FEATURE_GROUPS:-g1,g4}; NAME=deck_value

python tools/build_card_table.py
if [[ -n "${FROM_RUN:-}" ]]; then
  python tools/fetch_runs.py get "$FROM_RUN" logs
  DATA="runs/$FROM_RUN/logs/value_data/$NAME.npz"
else
  python tools/extract_value_features.py --whole-day --days "$DAYS" --episodes 100000 --top-frac "$TOP" \
    --bucket-games "$BUCKET" --anchors "$ANCHORS" --name "$NAME" --max-minutes 90
  DATA="logs/value_data/$NAME.npz"
fi
python tools/train_value_model.py "$DATA" --groups "$FEATURE_GROUPS" --baseline agents/v9/value_weights.npz

# candidate: v9 with the deck-specific value model; baseline: v9 as submitted
CAND=/tmp/v9_deckvalue
rm -rf "$CAND" && cp -r agents/v9 "$CAND"
cp reports/artifacts/value_weights.npz "$CAND/value_weights.npz"
cp agent/card_table.json "$CAND/" && cp agent/card_table.json agents/v9/
SEARCH_BUDGET_SCALE="$SCALE" python tools/run_matches.py "$CAND" agents/v9 -n "$N" --workers 0 \
  --seed 10 --engine-seed 10 --replays all
SEARCH_BUDGET_SCALE="$SCALE" python tools/run_matches.py "$CAND" first -n 100 --workers 0 --seed 11 --replays all
