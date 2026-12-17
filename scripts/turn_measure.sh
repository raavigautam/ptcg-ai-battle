#!/usr/bin/env bash
# v11 step 1 (docs/strategy/v11.md, sections 6 and 8): where does the new v11 agent lose turns?
# Owner, 2026-12-17: only the new model is measured (not v8, v9 or older); run it once agent/ is the
# v11 agent. Its own chain prediction (LAST_PREDICTION) is scored when it publishes one.
# Plays each agent against the field decks (decks/meta, played by the search pilot, as step 0),
# seeded and paired, with --search-inputs so positions can be replayed; then
#   tools/turn_regret.py  turn regret + the chain's simulated predictions (engine, sampled turns)
#   tools/turn_metrics.py every turn labelled: attack, prizes, race, non-prize endings, loop links
# Report: reports/artifacts/turn_metrics.json (+ the printed report in the log; no card names).
# Railway only (card data; Kaggle token if META=1). Env overrides:
#   AGENTS ("v11=agent")  N (6, even: matches per agent and deck)  SCALE (0.3)
#   DECKS (decks/meta)  META (1: rebuild DECKS from META_DAYS (3) daily datasets if meta.json is missing)
#   JUDGE (agents/v8: one value model judges every agent)  REGRET_GAMES (60 per agent; 0 = skip regret)
#   WORLDS (16)  K (10)  TURNS (6 per game)
set -euo pipefail
cd "$(dirname "$0")/.."
AGENTS=${AGENTS:-"v11=agent"}; N=${N:-6}; SCALE=${SCALE:-0.3}; DECKS=${DECKS:-decks/meta}
META=${META:-1}; META_DAYS=${META_DAYS:-3}; JUDGE=${JUDGE:-agents/v8}; REGRET_GAMES=${REGRET_GAMES:-60}
WORLDS=${WORLDS:-16}; K=${K:-10}; TURNS=${TURNS:-6}

python tools/build_card_table.py
if [[ "$META" == "1" && ! -f "$DECKS/meta.json" ]]; then
  python tools/meta_report.py --days "$META_DAYS" --write-decks "$DECKS" --decks-k 8
fi
cp agent/card_table.json "$JUDGE/"

TMP=$(mktemp -d)
python - "$TMP" "$DECKS" <<'PY'
import json, shutil, sys
from pathlib import Path
tmp, decks = Path(sys.argv[1]), Path(sys.argv[2])
for d in json.loads((decks / "meta.json").read_text())["decks"]:
    folder = tmp / Path(d["file"]).stem
    folder.mkdir()
    shutil.copy("agents/search_pilot/main.py", folder / "main.py")
    shutil.copy("agent/search_core.py", folder / "search_core.py")  # the pilot's rollout policy
    shutil.copy(decks / d["file"], folder / "deck.csv")
    print(f"{folder.name}\tweight {d['weight']}")
PY

seed=40
for pair in $AGENTS; do
  label=${pair%%=*}; agent=${pair#*=}
  if [[ -f "$agent/value_weights.npz" || -f "$agent/policy_weights.npz" ]]; then cp agent/card_table.json "$agent/"; fi
  before=$(ls replays 2>/dev/null | sort || true)
  for dir in "$TMP"/*/; do
    cp "$agent/deck.csv" "$dir/opp_deck.csv"
    echo "== MEASURE $label ($agent) vs $(basename "$dir")"
    SEARCH_BUDGET_SCALE="$SCALE" python tools/run_matches.py "$agent" "$dir" -n "$N" --workers 0 \
      --seed "$seed" --engine-seed "$seed" --replays all --search-inputs
  done
  after=$(ls replays | sort)
  comm -13 <(echo "$before") <(echo "$after") | sed 's#^#replays/#' > "logs/turn_folders_$label.txt"
  if [[ "$REGRET_GAMES" != "0" ]]; then
    # spread the regret sample over every field deck: the newest folders, MAX games in total
    mapfile -t folders < "logs/turn_folders_$label.txt"
    python tools/turn_regret.py "${folders[@]}" --judge "$JUDGE" --workers 0 --worlds "$WORLDS" --k "$K" \
      --turns-per-game "$TURNS" --max-games "$REGRET_GAMES" --out "logs/turn_regret/$label.jsonl" \
      || echo "turn_regret failed for $label (the run goes on)"
  fi
  ./scripts/checkpoint.sh
done

mapfile -t all < <(cat logs/turn_folders_*.txt)
python tools/turn_metrics.py "${all[@]}" --value-agent "$JUDGE" --card-table agent/card_table.json \
  --regret logs/turn_regret/*.jsonl --out logs/turn_metrics --json reports/artifacts/turn_metrics.json
