#!/usr/bin/env bash
# v11 submission (docs/strategy/v11.md section 14): vendor step 3a's agent-half run into agent/, check the
# bundle, gate on stage 3 in Kaggle's environment, then submit. Railway only (Kaggle token, bucket keys,
# card data). The owner's go-ahead is given through the coordinator before this runs.
#   RUN (required): the step 3a run whose reports/artifacts hold move_models/ (with ft-849.npz) and
#                   deck_belief.json
#   N_FIRST (6), N_RANDOM (3): stage 3 matches, played in two parallel processes
#   MAX_GAME_S (300): the most our agent may spend in one game in Kaggle's env (Kaggle allows 600)
#   SUBMIT (1): 0 = everything but the submit; MSG: the submission message
set -euo pipefail
cd "$(dirname "$0")/.."
RUN=${RUN:?set RUN=<step 3a run id>}
N_FIRST=${N_FIRST:-6}; N_RANDOM=${N_RANDOM:-3}; MAX_GAME_S=${MAX_GAME_S:-300}; SUBMIT=${SUBMIT:-1}
MSG=${MSG:-"v11: Mega Lopunny ex, move models + search"}

python tools/build_card_table.py
python tools/fetch_runs.py get "$RUN" reports/artifacts
ART="runs/$RUN/reports/artifacts"
[[ -f "$ART/move_models/index.json" && -f "$ART/move_models/ft-849.npz" ]] \
  || { echo "no move_models/index.json or ft-849.npz in $ART"; exit 1; }
python tools/v11_bundle.py vendor "$ART" --policy ft-849.npz
python tools/v11_bundle.py check
python tools/v11_bundle.py names || true
./scripts/build_submission.sh

# stage 3: Kaggle's own environment, every search logged, two processes side by side
export SEARCH_SMOKE_LOG=logs/kenv.jsonl
rm -f "$SEARCH_SMOKE_LOG"
python tools/kaggle_env_match.py first -n "$N_FIRST" --fail-on-error --replays all & p1=$!
python tools/kaggle_env_match.py random -n "$N_RANDOM" --fail-on-error --replays all & p2=$!
rc=0
wait "$p1" || rc=1
wait "$p2" || rc=1
[[ "$rc" == 0 ]] || { echo "Stage 3 failed: agent errors in Kaggle's env"; exit 1; }
python tools/v11_bundle.py kenv "$SEARCH_SMOKE_LOG" --max-game-s "$MAX_GAME_S"
python tools/search_smoke_report.py "$SEARCH_SMOKE_LOG" || true
python tools/turn_search_report.py "$SEARCH_SMOKE_LOG" || true
./scripts/checkpoint.sh || true

if [[ "$SUBMIT" == "1" ]]; then
  ./scripts/submit.sh "$MSG"
  # || true: head closes the pipe early, and pipefail would fail a run whose submit succeeded
  kaggle competitions submissions -c the-pokemon-company-ptcg-ai-battle-challenge-playground | head -6 || true
else
  echo "SUBMIT=0: gates passed, not submitting"
fi
