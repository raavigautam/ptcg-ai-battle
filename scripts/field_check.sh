#!/usr/bin/env bash
# v11 step 0 (docs/strategy/v11.md §12): is the test's field realistic? Build the field and its real
# deck-vs-deck results from the daily leaderboard data (tools/meta_report.py --write-decks), let the
# pilots play every pair of field decks (seeded, paired), and compare their results with the real
# matchup matrix (tools/field_check.py). Only real leaderboard data; none of our agents play.
# Railway only (Kaggle token, card data). Env overrides:
#   N (10, even: matches per pair)  SCALE (0.3: SEARCH_BUDGET_SCALE)  PILOT (search: agents/search_pilot;
#   or a folder whose main.py plays any deck, e.g. step 3a's move-model pilot)  DECKS (decks/meta)
#   META (1: rebuild DECKS from the newest META_DAYS (7) daily datasets; 0 reuses them)  DECKS_K (8)
set -euo pipefail
cd "$(dirname "$0")/.."
N=${N:-10}; SCALE=${SCALE:-0.3}; PILOT=${PILOT:-search}; DECKS=${DECKS:-decks/meta}
META=${META:-1}; META_DAYS=${META_DAYS:-7}; DECKS_K=${DECKS_K:-8}

python tools/build_card_table.py
if [[ "$META" == "1" ]]; then
  python tools/meta_report.py --days "$META_DAYS" --write-decks "$DECKS" --decks-k "$DECKS_K"
  ./scripts/checkpoint.sh  # bank the field and its real matchup matrix first
fi
mkdir -p reports/artifacts && cp "$DECKS/meta.json" reports/artifacts/field_meta.json

TMP=$(mktemp -d)
python - "$TMP" "$DECKS" "$PILOT" <<'PY'
import json, shutil, sys
from pathlib import Path
tmp, decks, pilot = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
src = Path("agents/search_pilot") if pilot == "search" else Path(pilot)
for d in json.loads((decks / "meta.json").read_text())["decks"]:
    folder = tmp / Path(d["file"]).stem  # meta-<attacker>
    shutil.copytree(src, folder, ignore=shutil.ignore_patterns("deck.csv", "opp_deck.csv", "__pycache__"))
    if pilot == "search":  # the search pilot's rollouts use the shared core's generic policy
        shutil.copy("agent/search_core.py", folder / "search_core.py")
    if Path("agent/card_table.json").exists():
        shutil.copy("agent/card_table.json", folder / "card_table.json")
    shutil.copy(decks / d["file"], folder / "deck.csv")
    print(f"{folder.name}\tweight {d['weight']}\tseats {d['seats']}")
PY

START=$(date -u +%Y%m%d-%H%M%S)
dirs=("$TMP"/*/)
seed=30
for ((i = 0; i < ${#dirs[@]}; i++)); do
  for ((j = i + 1; j < ${#dirs[@]}; j++)); do
    a=${dirs[i]%/}; b=${dirs[j]%/}
    cp "$b/deck.csv" "$a/opp_deck.csv"; cp "$a/deck.csv" "$b/opp_deck.csv"  # each pilot's guess: the real list
    echo "== FIELD $(basename "$a") vs $(basename "$b")"
    SEARCH_BUDGET_SCALE="$SCALE" python tools/run_matches.py "$a" "$b" -n "$N" --workers 0 \
      --seed "$seed" --engine-seed "$seed" --replays all
    seed=$((seed + 1))
  done
  # a partial comparison after each deck's pairs, banked, so a stopped run keeps what it measured
  python tools/field_check.py --since "$START" --decks "$DECKS" || echo "Partial report failed (the run goes on)."
  ./scripts/checkpoint.sh
done
python tools/field_check.py --since "$START" --decks "$DECKS"
