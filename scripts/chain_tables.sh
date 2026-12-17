#!/usr/bin/env bash
# v11 step 3b (docs/strategy/v11.md 4.1, 4.2, 4.6): learn the chain's tables from top players' daily
# leaderboard games and score the chain on a held-out day against step 1's bar.
#   tools/daily_turns.py         TRAIN_DATES (top TOP_FRAC, TRAIN_EPISODES in total) and TEST_DATE (TEST_EPISODES:
#                                the same 200 episodes as step 1's 2026-12-16 baseline), rebuilt as replays in
#                                $WORK (outside replays/, so they are neither uploaded nor turned into viewer pages)
#   tools/build_chain_tables.py  gust / switch cards, wall table, heads, race rate, win blend -> chain_tables.json;
#                                then the test-day score (CHAIN_EVAL, CHAIN_WIN, CHAIN_WALLS, STEP1_BAR lines)
# Output: reports/artifacts/chain_tables.json (commit it as agent/chain_tables.json) and chain_eval.json.
# Railway only (Kaggle token, card data). Env overrides: TRAIN_DATES TEST_DATE TRAIN_EPISODES TEST_EPISODES TOP_FRAC
set -euo pipefail
cd "$(dirname "$0")/.."
TRAIN_DATES=${TRAIN_DATES:-2026-12-13,2026-12-14,2026-12-15}; TEST_DATE=${TEST_DATE:-2026-12-16}
TRAIN_EPISODES=${TRAIN_EPISODES:-600}; TEST_EPISODES=${TEST_EPISODES:-200}; TOP_FRAC=${TOP_FRAC:-0.3}
WORK=${WORK:-/tmp/chain-replays}

python tools/build_card_table.py
python tools/daily_turns.py --date "$TRAIN_DATES" --episodes "$TRAIN_EPISODES" --top-frac "$TOP_FRAC" \
  --no-keep-input --out "$WORK/train"
python tools/daily_turns.py --date "$TEST_DATE" --episodes "$TEST_EPISODES" --top-frac "$TOP_FRAC" \
  --no-keep-input --out "$WORK/test"
python tools/build_chain_tables.py --train "$WORK/train" --test "$WORK/test" \
  --out reports/artifacts/chain_tables.json --report reports/artifacts/chain_eval.json
./scripts/checkpoint.sh
