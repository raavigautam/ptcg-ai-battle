#!/usr/bin/env bash
# v11.2 (docs/strategy/v11.2.md): train every learned part on the v11 encoder from leaderboard data only (Kaggle's
# daily datasets of top players' games), put it in agent/, gate on stage 3 in Kaggle's engine, submit. Railway only
# (Kaggle token, bucket keys, card data). Owner's go-ahead 2026-12-18; no evals or A/B by the owner's call.
# Order (each step reads the one before): chain tables -> v11 value model (its features read the chain's tables)
# -> chain win blend refitted on the value model -> v11 move models (their option features read the tables).
#   DAYS (4) EPISODES (2000) TOP_FRAC (0.3): games for the chain and the value model
#   MOVE_DAYS (8) GEN_SEATS (2000) GEN_HIDDEN (256,128,64) TRAIN_SEATS (300) FIELD_K (10): move models
#   FROM_RUN=<run id>: take steps 1-5's models from that run's banked artifacts, then stage 3 and submit
#   N_FIRST (6) N_RANDOM (3) MAX_GAME_S (300): stage 3;  SUBMIT (1): 0 = everything but the submit;  MSG
set -euo pipefail
cd "$(dirname "$0")/.."
DAYS=${DAYS:-4}; EPISODES=${EPISODES:-2000}; TOP_FRAC=${TOP_FRAC:-0.3}
MOVE_DAYS=${MOVE_DAYS:-8}; GEN_SEATS=${GEN_SEATS:-2000}; GEN_HIDDEN=${GEN_HIDDEN:-256,128,64}
TRAIN_SEATS=${TRAIN_SEATS:-300}; FIELD_K=${FIELD_K:-10}
N_FIRST=${N_FIRST:-6}; N_RANDOM=${N_RANDOM:-3}; MAX_GAME_S=${MAX_GAME_S:-300}; SUBMIT=${SUBMIT:-1}
MSG=${MSG:-"v11.2: every learned part v11-native (v11 encoder, value model, chain tables, move models)"}
WORK=${WORK:-/tmp/v11_2}
ART=reports/artifacts

python tools/build_card_table.py
if [[ -n "${FROM_RUN:-}" ]]; then
  echo "=== 1-5. models from run $FROM_RUN (trained there; no retraining)"
  python tools/fetch_runs.py get "$FROM_RUN" reports/artifacts
  ART="runs/$FROM_RUN/reports/artifacts"
  cp "$ART/v11_value.npz" agent/v11_value.npz
  cp "$ART/chain_tables.json" agent/chain_tables.json
  python tools/v11_bundle.py vendor "$ART"
else
rm -f agent/v11_value.npz agent/chain_tables.json

echo "=== 1. top players' games as replays ($DAYS days, $EPISODES episodes, top $TOP_FRAC)"
python tools/daily_turns.py --days "$DAYS" --episodes "$EPISODES" --top-frac "$TOP_FRAC" --no-keep-input \
  --out "$WORK/games"

echo "=== 2. chain tables (first pass: no value model yet)"
python tools/build_chain_tables.py --train "$WORK/games" --out "$ART/chain_tables.json" --report "$ART/chain_eval.json"
cp "$ART/chain_tables.json" agent/chain_tables.json

echo "=== 3. v11 value model (win + prizes over the next two turns)"
python tools/train_v11_value.py "$WORK/games" --out "$ART/v11_value.npz"
cp "$ART/v11_value.npz" agent/v11_value.npz
./scripts/checkpoint.sh || true

echo "=== 4. chain tables refitted with the v11 value model in the win blend"
python tools/build_chain_tables.py --train "$WORK/games" --out "$ART/chain_tables.json" --report "$ART/chain_eval.json"
cp "$ART/chain_tables.json" agent/chain_tables.json
python - <<'PY'
import json, sys
sys.path.insert(0, "agent")
import chain, v11_value
raw = json.load(open("agent/chain_tables.json"))
assert raw.get("features") == chain.FEATURES, "chain_tables.json features differ from agent/chain.py"
assert raw.get("blend"), "no value-model blend fitted"
t = chain.tables()
assert v11_value.get() is not None, "agent/v11_value.npz doesn't load"
print(f"chain tables loaded: wall {len(t['_wall'])} cards, gust {len(t['_gust'])}, switch {len(t['_switch'])}; "
      f"blend {raw['blend']}")
PY
./scripts/checkpoint.sh || true

echo "=== 5. v11 move models (generalist + one fine-tune per field deck, ours included)"
POLICY_FEATURES=v11_features python tools/opponent_model.py --days "$MOVE_DAYS" --half-life 7 \
  --train-seats "$TRAIN_SEATS" --test-seats 20 --eval-episodes 50 --gen-seats "$GEN_SEATS" --gen-test-seats 100 \
  --gen-hidden "$GEN_HIDDEN" --gen-epochs 15 --finetune --episode-half all --held-out none --field-k "$FIELD_K"
python tools/v11_bundle.py vendor "$ART"
./scripts/checkpoint.sh || true
fi
sha256sum agent/v11_value.npz agent/chain_tables.json agent/policy_weights.npz

echo "=== 6. bundle, stage 3 in Kaggle's engine"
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
