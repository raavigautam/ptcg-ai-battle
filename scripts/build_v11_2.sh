#!/usr/bin/env bash
# v11.2 (docs/strategy/v11.2.md): train our deck's value model and the chain's tables from daily leaderboard
# data, put them in agent/, gate on stage 3 in Kaggle's engine, then submit. Railway only (Kaggle token,
# bucket keys, card data). Owner's go-ahead given 2026-12-18; no A/B by the owner's call.
#   ANCHORS (849: Mega Lopunny ex)  DAYS (7)  TOP (0.5)  EXTRACT_MIN (60): value-model data
#   chain tables: TRAIN_DATES / TEST_DATE / TRAIN_EPISODES / TEST_EPISODES (scripts/chain_tables.sh defaults)
#   N_FIRST (6) N_RANDOM (3) MAX_GAME_S (300): stage 3;  SUBMIT (1): 0 = everything but the submit;  MSG
set -euo pipefail
cd "$(dirname "$0")/.."
ANCHORS=${ANCHORS:-849}; DAYS=${DAYS:-7}; TOP=${TOP:-0.5}; EXTRACT_MIN=${EXTRACT_MIN:-60}
N_FIRST=${N_FIRST:-6}; N_RANDOM=${N_RANDOM:-3}; MAX_GAME_S=${MAX_GAME_S:-300}; SUBMIT=${SUBMIT:-1}
MSG=${MSG:-"v11.2: chain tables + Mega Lopunny ex value model (v11.1 + trained leaf)"}
NAME=lopunny_value

python tools/build_card_table.py

echo "=== 1. value model on our deck's positions (anchors $ANCHORS, $DAYS days, top $TOP)"
python tools/extract_value_features.py --whole-day --days "$DAYS" --episodes 100000 --top-frac "$TOP" \
  --bucket-games 0 --anchors "$ANCHORS" --name "$NAME" --max-minutes "$EXTRACT_MIN"
./scripts/checkpoint.sh || true
python tools/train_value_model.py "logs/value_data/$NAME.npz" --groups g1,g4 --baseline agent/value_weights.npz
[[ -s reports/artifacts/value_weights.npz ]] || { echo "no value_weights.npz written"; exit 1; }
cp reports/artifacts/value_weights.npz agent/value_weights.npz
./scripts/checkpoint.sh || true

echo "=== 2. chain tables (win blend fitted on the new value model)"
./scripts/chain_tables.sh
[[ -s reports/artifacts/chain_tables.json ]] || { echo "no chain_tables.json written"; exit 1; }
cp reports/artifacts/chain_tables.json agent/chain_tables.json
# chain.tables() silently ignores a file whose feature list differs: fail here instead of shipping placeholders
python - <<'PY'
import json, sys
sys.path.insert(0, "agent")
import chain
raw = json.load(open("agent/chain_tables.json"))
assert raw.get("features") == chain.FEATURES, "chain_tables.json features differ from agent/chain.py"
t = chain.tables()
print(f"chain tables loaded: wall {len(t['_wall'])} cards, gust {len(t['_gust'])}, switch {len(t['_switch'])},"
      f" keys {sorted(k for k in raw if k in chain.DEFAULT_TABLES)}")
PY
sha256sum agent/value_weights.npz agent/chain_tables.json

echo "=== 3. bundle, stage 3 in Kaggle's engine"
python tools/v11_bundle.py check
./scripts/build_submission.sh
export SEARCH_SMOKE_LOG=logs/kenv.jsonl
rm -f "$SEARCH_SMOKE_LOG"
python tools/kaggle_env_match.py first -n "$N_FIRST" --fail-on-error --replays all & p1=$!
python tools/kaggle_env_match.py random -n "$N_RANDOM" --fail-on-error --replays all & p2=$!
rc=0
wait "$p1" || rc=1
wait "$p2" || rc=1
[[ "$rc" == 0 ]] || { echo "Stage 3 failed: agent errors in Kaggle's env"; exit 1; }
python tools/v11_bundle.py kenv "$SEARCH_SMOKE_LOG" --max-game-s "$MAX_GAME_S"
python tools/turn_search_report.py "$SEARCH_SMOKE_LOG" || true
./scripts/checkpoint.sh || true

if [[ "$SUBMIT" == "1" ]]; then
  ./scripts/submit.sh "$MSG"
  kaggle competitions submissions -c the-pokemon-company-ptcg-ai-battle-challenge-playground | head -6 || true
else
  echo "SUBMIT=0: gates passed, not submitting"
fi
