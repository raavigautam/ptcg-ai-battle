#!/usr/bin/env bash
# Ladder (stage 4, first version): our agent against every deck in decks/pool/, each
# played by agents/pilot (first options). Prints one line per deck, held-out decks marked.
#   N=200 ./scripts/ladder.sh                 (AGENT=agent by default)
#   AGENT=agents/v2 N=200 ./scripts/ladder.sh  (the same pool for the previous best)
set -euo pipefail
cd "$(dirname "$0")/.."
AGENT="${AGENT:-agent}"
N="${N:-200}"
TMP=$(mktemp -d)
python - "$TMP" <<'PY'
import json, shutil, sys
from pathlib import Path
tmp = Path(sys.argv[1])
pool = json.loads(Path("decks/pool/pool.json").read_text())
for d in pool["decks"]:
    folder = tmp / Path(d["file"]).stem
    folder.mkdir()
    shutil.copy("agents/pilot/main.py", folder / "main.py")
    shutil.copy(Path("decks/pool") / d["file"], folder / "deck.csv")
    print(f"{folder.name}\t{'HELD-OUT' if d.get('held_out') else 'tuning'}\t{d['source']}\t{d.get('note', '')}")
PY
for dir in "$TMP"/*/; do
  name=$(basename "$dir")
  echo "== LADDER $AGENT vs $name"
  python tools/run_matches.py "$AGENT" "$dir" -n "$N" --workers 0 --replays losses
done
