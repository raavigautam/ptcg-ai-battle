"""Print the engine's card data for cards by name (every column, every printing).

  python tools/card_text.py "Crustle" "Budew" "Steven's Metang"

Used to check strategy claims against the real card text before coding rules on them
(docs/lessons-learned.md). Needs data/ (runs on Railway). Card text is licensed: read it
in the run log, never commit or paste it into issues or PRs.
"""

import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CARD_CSV = ROOT / "data" / "EN_Card_Data_R2_full.csv"


def norm(s: str) -> str:
    return s.replace("’", "'").replace("é", "e").lower().strip()


def main():
    names = [norm(n) for n in sys.argv[1:]]
    if not CARD_CSV.exists():
        sys.exit("data/ card list not found (run on Railway).")
    with open(CARD_CSV, encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    for want in names:
        hits = [r for r in rows if norm(r.get("Card Name", "")) == want]
        print(f"\n##### {want}: {len(hits)} row(s)")
        seen = set()
        for r in hits:
            text = " | ".join(f"{k}: {v}" for k, v in r.items() if v not in (None, ""))
            if text in seen:
                continue
            seen.add(text)
            print(text)


if __name__ == "__main__":
    main()
