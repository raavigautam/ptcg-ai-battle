#!/usr/bin/env bash
# Ladder (stage 4): our agent against every deck in decks/pool/. Prints one line per deck,
# held-out decks marked, then the calibration against Kaggle (tools/ladder_calibration.py).
#   N=200 ./scripts/ladder.sh                       (AGENT=agent by default)
#   AGENT=agents/v2 N=200 ./scripts/ladder.sh        (the same pool for the previous best)
#   PILOT=search  pool decks played by agents/search_pilot (default: agents/pilot, first options)
#   SET=real      only the real leaderboard decks (default: all)
set -euo pipefail
cd "$(dirname "$0")/.."
AGENT="${AGENT:-agent}"
N="${N:-200}"
PILOT="${PILOT:-first}"
SET="${SET:-all}"
TMP=$(mktemp -d)
python - "$TMP" "$AGENT" "$PILOT" "$SET" <<'PY'
import json, shutil, sys
from pathlib import Path
tmp, agent, pilot, which = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3], sys.argv[4]
src = Path("agents/search_pilot/main.py" if pilot == "search" else "agents/pilot/main.py")
pool = json.loads(Path("decks/pool/pool.json").read_text())
for d in pool["decks"]:
    if which == "real" and not d["source"].startswith("ladder"):
        continue
    folder = tmp / Path(d["file"]).stem
    folder.mkdir()
    shutil.copy(src, folder / "main.py")
    if pilot == "search":  # the pilot's rollouts use the v7 shared core
        shutil.copy("agent/search_core.py", folder / "search_core.py")
    shutil.copy(Path("decks/pool") / d["file"], folder / "deck.csv")
    shutil.copy(agent / "deck.csv", folder / "opp_deck.csv")  # the search pilot's guess at our deck
    print(f"{folder.name}\t{'HELD-OUT' if d.get('held_out') else 'tuning'}\t{d['source']}\t{d.get('note', '')}")
PY
START=$(date -u +%Y%m%d-%H%M%S)
for dir in "$TMP"/*/; do
  name=$(basename "$dir")
  echo "== LADDER $AGENT vs $name (pilot: $PILOT)"
  python tools/run_matches.py "$AGENT" "$dir" -n "$N" --workers 0 --replays losses
done
python tools/ladder_calibration.py --since "$START"
