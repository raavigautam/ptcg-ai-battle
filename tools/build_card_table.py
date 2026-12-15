"""Build agent/card_table.json: numbers-only card stats for v8's value features.

Usage (needs data/, so Railway or a laptop with the card data):
  python tools/build_card_table.py            # write agent/card_table.json
  python tools/build_card_table.py --report   # also print how each column parsed

Owner's decision (docs/strategy/v8.md, audit): the submission may carry a derived numeric
table for every card, as the licence allows for competition use. The table holds numbers
only (no names or text) and is git-ignored: scripts/build_submission.sh rebuilds it from
data/ at packaging time, so it never enters git.

One row per card id: [kind, hp, prizes, stage, retreat, max_damage, min_cost, max_cost]
  kind: 0 Pokémon, 1 Trainer, 2 Energy
  prizes: 1 / 2 (ex) / 3 (Mega ex), as the engine counts them (docs/game-rules.md)
  stage: 0 Basic, 1 Stage 1, 2 Stage 2 (Pokémon only, else 0)
  max_damage: the largest printed base damage over the card's attacks (120+ and 50x read as
  120 and 50), min_cost / max_cost: energies in its cheapest / dearest attack
"""

import argparse
import collections
import csv
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CARD_CSV = ROOT / "data" / "EN_Card_Data_R2_full.csv"
OUT = ROOT / "agent" / "card_table.json"
FIELDS = ["kind", "hp", "prizes", "stage", "retreat", "max_damage", "min_cost", "max_cost"]
STAGE_COL = "Stage (Pokémon)/Type (Energy and Trainer)"


def num(s: str) -> int | None:
    m = re.search(r"\d+", s or "")
    return int(m.group()) if m else None


NA = {"", "-", "—", "n/a", "N/A"}


def count_symbols(s: str) -> int:
    """Energy symbols in a cost cell ({X} typed, ● Colorless) or a retreat cell (a number).
    "n/a" and other text with no symbols count 0."""
    s = (s or "").strip()
    if s in NA:
        return 0
    if s.isdigit():
        return int(s)
    return s.count("{") + s.count("●")


def kind_of(rows: list[dict]) -> int:
    """From the Stage/Type column: "Basic Pokémon", "Stage 1 Pokémon", ... vs "Item",
    "Supporter", "Pokémon Tool", "Stadium", "Basic Energy", "Special Energy"."""
    s = (rows[0].get(STAGE_COL) or "").lower()
    if "energy" in s:
        return 2
    if "pokémon" in s and "tool" not in s:
        return 0
    return 1


def prizes_of(rows: list[dict]) -> int:
    rule = " ".join(r.get("Rule") or "" for r in rows).lower()
    if "mega" in rule:
        return 3
    return 2 if re.search(r"\bex\b", rule) else 1


def stage_of(rows: list[dict]) -> int:
    s = " ".join(r.get(STAGE_COL) or "" for r in rows).lower()
    return 2 if "stage 2" in s else 1 if "stage 1" in s else 0


def is_attack(r: dict) -> bool:
    """An attack row has an energy cost or printed damage; Ability rows have neither."""
    return count_symbols(r.get("Cost") or "") > 0 or num(r.get("Damage") or "") is not None


def card_row(rows: list[dict]) -> list[int]:
    kind = kind_of(rows)
    if kind != 0:
        return [kind, 0, 0, 0, 0, 0, 0, 0]
    first = rows[0]
    attacks = [r for r in rows if is_attack(r)]
    dmg = [num(r.get("Damage") or "") or 0 for r in attacks]
    cost = [count_symbols(r.get("Cost") or "") for r in attacks]
    return [0, num(first.get("HP") or "") or 0, prizes_of(rows), stage_of(rows),
            count_symbols(first.get("Retreat") or ""), max(dmg, default=0),
            min(cost, default=0), max(cost, default=0)]


def load(path: Path = CARD_CSV) -> dict[int, list[dict]]:
    by_id: dict[int, list[dict]] = collections.defaultdict(list)
    with open(path, encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            try:
                by_id[int(row["Card ID"])].append(row)
            except (KeyError, ValueError):
                continue
    return by_id


def build(by_id: dict[int, list[dict]]) -> dict:
    return {"fields": FIELDS, "cards": {str(cid): card_row(rows) for cid, rows in sorted(by_id.items())}}


def report(by_id: dict[int, list[dict]], table: dict):
    """How each column parsed: distinct values of the categorical columns, formats of the
    numeric ones (shapes only: digits become 9, letters a), and the parsed spread."""
    rows = [r for rs in by_id.values() for r in rs]
    print(f"{len(by_id)} card ids, {len(rows)} rows")
    for col in ["Category", STAGE_COL, "Rule"]:
        c = collections.Counter((r.get(col) or "").strip() for r in rows)
        print(f"{col}: {len(c)} values: {c.most_common(15)}")
    for col in ["HP", "Retreat", "Cost", "Damage"]:
        shapes = collections.Counter(re.sub(r"[A-Za-z]", "a", re.sub(r"\d", "9", (r.get(col) or "").strip())) for r in rows)
        print(f"{col} shapes: {shapes.most_common(15)}")
    cards = list(table["cards"].values())
    for i, f in enumerate(FIELDS):
        c = collections.Counter(row[i] for row in cards if row[0] == 0 or f == "kind")
        print(f"parsed {f}: {sorted(c.items())[:25]}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--report", action="store_true")
    args = ap.parse_args()
    if not CARD_CSV.exists():
        print(f"{CARD_CSV} missing: the card table needs the competition data", file=sys.stderr)
        return 1
    by_id = load()
    table = build(by_id)
    OUT.write_text(json.dumps(table, separators=(",", ":")) + "\n")
    print(f"Wrote {OUT.relative_to(ROOT)}: {len(table['cards'])} cards")
    if args.report:
        report(by_id, table)
    return 0


if __name__ == "__main__":
    sys.exit(main())
