"""Build the ladder's opponent pool from the decks real opponents played on the leaderboard.

Kaggle's replays hold each player's full 60-card deck (the first answer of every game),
so `tools/kaggle_episodes.py` already saved the real decks in episodes.jsonl. This tool
writes one deck per distinct list into decks/pool/ and records it in decks/pool/pool.json.

  python tools/opponent_pool.py logs/kaggle_episodes/*/episodes.jsonl
  python tools/opponent_pool.py logs/kaggle_episodes/*/episodes.jsonl --print   # also print the ids

On Railway the decks land in the bucket with the run; --print puts each list in the log
as one line of card IDs so it can be committed (card IDs only, no card text).
Pool decks are played by agents/pilot (first options) in scripts/ladder.sh.
"""

import argparse
import collections
import csv
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
POOL = ROOT / "decks" / "pool"
CARD_CSV = ROOT / "data" / "EN_Card_Data_R2_full.csv"


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40] or "deck"


def card_names() -> dict[int, str]:
    names: dict[int, str] = {}
    if CARD_CSV.exists():
        with open(CARD_CSV, encoding="utf-8-sig") as f:
            for row in csv.DictReader(f):
                try:
                    names.setdefault(int(row["Card ID"]), row.get("Card Name", ""))
                except (KeyError, ValueError):
                    continue
    return names


def summary(deck: list[int], names: dict[int, str], top: int = 6) -> str:
    """The deck's most-played non-energy cards, e.g. '4 Dhelmise, 4 Shuppet'."""
    counts = collections.Counter(deck)
    named = [(n, names.get(c, str(c))) for c, n in counts.most_common()]
    named = [(n, s) for n, s in named if "Energy" not in s] or named
    return ", ".join(f"{n} {s}" for n, s in named[:top])


def load_pool() -> dict:
    path = POOL / "pool.json"
    return json.loads(path.read_text()) if path.exists() else {"decks": []}


def save_pool(pool: dict) -> None:
    POOL.mkdir(parents=True, exist_ok=True)
    (POOL / "pool.json").write_text(json.dumps(pool, indent=1) + "\n")


def add_deck(pool: dict, name: str, deck: list[int], source: str, note: str = "") -> bool:
    """Add a deck unless the same 60 cards are already in the pool. True if added."""
    if len(deck) != 60:
        return False
    key = sorted(deck)
    for d in pool["decks"]:
        path = POOL / d["file"]
        if path.exists() and sorted(int(x) for x in path.read_text().split()) == key:
            return False
    file = f"{slug(name)}.csv"
    i = 2
    while (POOL / file).exists():
        file = f"{slug(name)}-{i}.csv"
        i += 1
    POOL.mkdir(parents=True, exist_ok=True)
    (POOL / file).write_text("\n".join(map(str, deck)) + "\n")
    pool["decks"].append({"file": file, "name": name, "source": source, "held_out": False, "note": note})
    return True


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("episodes", nargs="+", help="episodes.jsonl files from tools/kaggle_episodes.py")
    ap.add_argument("--print", action="store_true", help="print each new deck's card IDs on one line")
    args = ap.parse_args()

    names = card_names()
    pool = load_pool()
    seen: dict[tuple, list[str]] = collections.defaultdict(list)
    for path in args.episodes:
        for line in Path(path).read_text().splitlines():
            rec = json.loads(line)
            deck = rec.get("opponent_deck") or []
            if len(deck) == 60:
                seen[tuple(sorted(deck))].append(rec.get("opponent", "?"))
    if not seen:
        sys.exit("No opponent decks found (run tools/kaggle_episodes.py first).")
    added = 0
    for deck, opps in seen.items():
        opp = collections.Counter(opps).most_common(1)[0][0]
        note = summary(list(deck), names)
        if add_deck(pool, f"ladder {opp}", list(deck), f"ladder: {opp} ({len(opps)} episodes)", note):
            added += 1
            d = pool["decks"][-1]
            print(f"ADDED {d['file']}: {d['source']} | {note}")
            if args.print:
                print(f"DECK {d['file']} {' '.join(map(str, deck))}")
    save_pool(pool)
    print(f"{len(seen)} distinct opponent decks, {added} new; pool now {len(pool['decks'])} decks")


if __name__ == "__main__":
    main()
