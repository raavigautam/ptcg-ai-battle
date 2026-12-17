#!/usr/bin/env bash
# v11 step 0 (docs/strategy/v11.md): the calibrated field test. Each of our submitted agents plays
# every field deck (decks/meta: the most-played archetypes' most common lists, from the daily data,
# played by PILOT), seeded and paired; tools/calibration_report.py then compares each agent's
# field score (win rate weighted by field share) with its real leaderboard score.
# Railway only (Kaggle token, card data). Env overrides:
#   N (12, even: matches per agent and deck)  SCALE (0.3: SEARCH_BUDGET_SCALE)  PILOT (search | first)
#   DECKS (decks/meta)  META (1: rebuild DECKS from the newest META_DAYS (7) daily datasets; 0 reuses it)
#   DECKS_K (8: field decks)  AGENTS ("label=folder ..."; default: every submission's frozen folder)
#   SCORES ("sub-v1=449,...": leaderboard scores to use where Kaggle's list lacks them)
set -euo pipefail
cd "$(dirname "$0")/.."
N=${N:-12}; SCALE=${SCALE:-0.3}; PILOT=${PILOT:-search}; DECKS=${DECKS:-decks/meta}
META=${META:-1}; META_DAYS=${META_DAYS:-7}; DECKS_K=${DECKS_K:-8}; SCORES=${SCORES:-}
AGENTS=${AGENTS:-"sub-v1=agents/v2 sub-v2=agents/v3 sub-v3=agents/sub_v3 sub-v4=agents/v4 sub-v5=agents/v5 sub-v6=agents/v6 sub-v7=agents/v7 sub-v8=agents/v8 sub-v9=agents/v9 sub-v9.1=agents/v9_1 sub-v9.2=agents/v9_2"}

python tools/build_card_table.py
if [[ "$META" == "1" ]]; then
  python tools/meta_report.py --days "$META_DAYS" --write-decks "$DECKS" --decks-k "$DECKS_K"
fi
mkdir -p logs
kaggle competitions submissions -c the-pokemon-company-ptcg-ai-battle-challenge-playground --csv \
  > logs/submissions.csv || echo "could not list submissions (scores from SCORES only)"
head -15 logs/submissions.csv || true

TMP=$(mktemp -d)
python - "$TMP" "$DECKS" "$PILOT" <<'PY'
import json, shutil, sys
from pathlib import Path
tmp, decks, pilot = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
src = Path("agents/search_pilot/main.py" if pilot == "search" else "agents/pilot/main.py")
for d in json.loads((decks / "meta.json").read_text())["decks"]:
    folder = tmp / Path(d["file"]).stem
    folder.mkdir()
    shutil.copy(src, folder / "main.py")
    if pilot == "search":  # the pilot's rollouts use the shared core's generic policy
        shutil.copy("agent/search_core.py", folder / "search_core.py")
    shutil.copy(decks / d["file"], folder / "deck.csv")
    print(f"{folder.name}\tweight {d['weight']}\tseats {d['seats']}")
PY

START=$(date -u +%Y%m%d-%H%M%S)
seed=20
for pair in $AGENTS; do
  label=${pair%%=*}; agent=${pair#*=}
  # agents with a value model or policy need the card table, or they silently play without it
  if [[ -f "$agent/value_weights.npz" || -f "$agent/policy_weights.npz" ]]; then cp agent/card_table.json "$agent/"; fi
  for dir in "$TMP"/*/; do
    cp "$agent/deck.csv" "$dir/opp_deck.csv"  # the pilot's guess at our deck
    echo "== CALIB $label ($agent) vs $(basename "$dir")"
    SEARCH_BUDGET_SCALE="$SCALE" python tools/run_matches.py "$agent" "$dir" -n "$N" --workers 0 \
      --seed "$seed" --engine-seed "$seed" --replays all
  done
  # a partial report after each agent, banked, so a stopped run still has its results so far
  python tools/calibration_report.py --since "$START" --decks "$DECKS" --agents "$AGENTS" \
    --submissions logs/submissions.csv --scores "$SCORES" || echo "Partial report failed (the run goes on)."
  ./scripts/checkpoint.sh
done
python tools/calibration_report.py --since "$START" --decks "$DECKS" --agents "$AGENTS" \
  --submissions logs/submissions.csv --scores "$SCORES"
