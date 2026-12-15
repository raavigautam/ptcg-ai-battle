"""Build agent/deck_prior.json: the opponent decks v7's search draws hidden cards from.

Usage: python tools/build_deck_prior.py [--include-held-out] [--check]

Takes the real leaderboard decks in decks/pool/ (source "ladder: ..."), one list of 60
card ids each. Held-out decks are left out by default, so the ladder's held-out check
stays meaningful (docs/strategy/v7.md, step 3). --check exits 1 if the file is stale.
"""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
POOL = ROOT / "decks" / "pool"
OUT = ROOT / "agent" / "deck_prior.json"


def build(include_held_out: bool = False) -> dict:
    pool = json.loads((POOL / "pool.json").read_text())
    decks = []
    for d in pool["decks"]:
        if not d["source"].startswith("ladder") or (d.get("held_out") and not include_held_out):
            continue
        ids = [int(x) for x in (POOL / d["file"]).read_text().split()]
        decks.append({"name": Path(d["file"]).stem, "ids": ids})
    return {"source": "decks/pool real decks" + ("" if include_held_out else ", held-out excluded"),
            "decks": decks}


def render(data: dict) -> str:
    lines = [f'  {{"name": {json.dumps(d["name"])}, "ids": {json.dumps(d["ids"])}}}' for d in data["decks"]]
    return '{"source": ' + json.dumps(data["source"]) + ', "decks": [\n' + ",\n".join(lines) + "\n]}\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--include-held-out", action="store_true")
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    text = render(build(a.include_held_out))
    if a.check:
        ok = OUT.exists() and OUT.read_text() == text
        print("deck prior up to date" if ok else "deck prior stale: run tools/build_deck_prior.py")
        return 0 if ok else 1
    OUT.write_text(text)
    print(f"wrote {OUT.relative_to(ROOT)}: {text.count('ids')} decks")
    return 0


if __name__ == "__main__":
    sys.exit(main())
