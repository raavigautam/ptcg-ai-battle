"""Check a deck list against the competition's card list, and optionally play it.

The deck list is plain text, one card per line: `<count> <name> (<SET> <number>)`.
The set part is optional. Lines starting with `#` are comments; lines starting with
`alt ` are alternates: checked and reported, not put in the deck.

  python tools/deck_check.py decks/metal_toolbox.txt
  python tools/deck_check.py decks/metal_toolbox.txt --write decks/metal_toolbox.csv
  python tools/deck_check.py decks/metal_toolbox.txt --games 50   # also play it vs `first`

For every card it prints FOUND with its card ID, AMBIGUOUS (several IDs share the name;
the one whose set matches is used if possible) or MISSING, plus similar names in the
card list for missing ones. When all 60 resolve it prints the IDs; with --games it plays
the deck through the real engine (agent/main.py with this deck) so the engine's own deck
check runs and the cards get used. Needs data/ (runs on Railway).
"""

import argparse
import csv
import re
import shutil
import subprocess
import sys
import tempfile
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CARD_CSV = ROOT / "data" / "EN_Card_Data_R2_full.csv"
LINE = re.compile(r"^(\d+)\s+(.+?)(?:\s*\(([A-Za-z0-9-]+)\s+([A-Za-z0-9-]+)\))?\s*(?:[–-]{1,2}\s.*)?$")
ENERGY_ALIAS = {
    "basic grass energy": "basic {g} energy", "basic fire energy": "basic {r} energy",
    "basic water energy": "basic {w} energy", "basic lightning energy": "basic {l} energy",
    "basic psychic energy": "basic {p} energy", "basic fighting energy": "basic {f} energy",
    "basic darkness energy": "basic {d} energy", "basic metal energy": "basic {m} energy",
}


def norm(name: str) -> str:
    n = name.replace("’", "'").replace("é", "e").lower()
    n = re.sub(r"\s+", " ", n).strip()
    return ENERGY_ALIAS.get(n, n)


def parse_list(text: str) -> list[dict]:
    """Deck entries: {count, name, set, number, alt}."""
    entries = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        alt = line.lower().startswith("alt ")
        if alt:
            line = line[4:].strip()
        m = LINE.match(line)
        if not m:
            raise ValueError(f"can't read deck line: {raw!r}")
        count, name, set_code, number = m.groups()
        entries.append({"count": int(count), "name": name.strip(), "set": set_code, "number": number, "alt": alt})
    return entries


def find_columns(header: list[str]) -> tuple[str | None, str | None]:
    """The card list's set-code and collector-number columns, if it has them."""
    set_col = next((h for h in header if re.search(r"\b(set|expansion)\b", h, re.IGNORECASE) and not re.search(r"name", h, re.IGNORECASE)), None)
    num_col = next((h for h in header if re.search(r"(collector|card) ?(number|no)|^number$|^no\.?$", h, re.IGNORECASE)), None)
    return set_col, num_col


def load_cards(path: Path = CARD_CSV) -> tuple[list[str], dict[str, list[dict]]]:
    """Header, and card rows grouped by normalized name (one entry per card ID)."""
    by_name: dict[str, list[dict]] = defaultdict(list)
    seen = set()
    with open(path, encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        header = list(reader.fieldnames or [])
        for row in reader:
            try:
                cid = int(row["Card ID"])
            except (KeyError, ValueError):
                continue
            if cid in seen:
                continue
            seen.add(cid)
            by_name[norm(row.get("Card Name", ""))].append({**row, "_id": cid})
    return header, by_name


def resolve(entry: dict, by_name: dict, set_col: str | None, num_col: str | None) -> dict:
    rows = by_name.get(norm(entry["name"]), [])
    if not rows:
        return {"status": "MISSING", "id": None, "ids": []}
    pick = rows[0]
    if len(rows) > 1 and entry["set"] and set_col:
        same_set = [r for r in rows if (r.get(set_col) or "").strip().upper() == entry["set"].upper()]
        if same_set and entry["number"] and num_col:
            same_set = [r for r in same_set if (r.get(num_col) or "").strip().lstrip("0") == entry["number"].lstrip("0")] or same_set
        pick = (same_set or rows)[0]
    return {"status": "FOUND" if len(rows) == 1 else "AMBIGUOUS", "id": pick["_id"], "ids": [r["_id"] for r in rows]}


def similar(name: str, by_name: dict, limit: int = 5) -> list[str]:
    words = [w for w in re.findall(r"[a-z]+", norm(name)) if w not in {"ex", "mega", "basic", "energy", "s"} and len(w) > 2]
    hits = [n for n in by_name if any(w in n for w in words)]
    return sorted(hits)[:limit]


def check(entries: list[dict], header: list[str], by_name: dict) -> tuple[list[int], bool]:
    set_col, num_col = find_columns(header)
    print(f"Card list: {len(by_name)} names. Set column: {set_col or 'none'}, number column: {num_col or 'none'}")
    ids, ok = [], True
    for e in entries:
        r = resolve(e, by_name, set_col, num_col)
        tag = "alt " if e["alt"] else ""
        where = f" ({e['set']} {e['number']})" if e["set"] else ""
        extra = ""
        if r["status"] == "AMBIGUOUS":
            extra = f"  ids {r['ids']}"
        elif r["status"] == "MISSING":
            sim = similar(e["name"], by_name)
            extra = f"  similar: {', '.join(sim)}" if sim else ""
        print(f"{r['status']:9} {tag}{e['count']} {e['name']}{where}" + (f" -> {r['id']}" if r["id"] else "") + extra)
        if e["alt"]:
            continue
        if r["id"] is None:
            ok = False
        else:
            ids += [r["id"]] * e["count"]
    main = [e for e in entries if not e["alt"]]
    total = sum(e["count"] for e in main)
    copies = Counter()
    for e in main:
        if not norm(e["name"]).startswith("basic {"):
            copies[norm(e["name"])] += e["count"]
    over = [n for n, c in copies.items() if c > 4]
    print(f"Total {total} cards" + ("" if total == 60 else "  << must be 60"))
    if over:
        print(f"More than 4 copies: {', '.join(over)}")
    return ids, ok and total == 60 and not over


def play(ids: list[int], label: str, games: int) -> int:
    """Play the deck with agent/main.py against `first` through the real engine."""
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp) / label
        folder.mkdir()
        shutil.copy(ROOT / "agent" / "main.py", folder / "main.py")
        (folder / "deck.csv").write_text("\n".join(map(str, ids)) + "\n")
        cmd = [sys.executable, str(ROOT / "tools" / "run_matches.py"), str(folder), "first",
               "-n", str(games), "--workers", "0", "--replays", "all"]
        return subprocess.call(cmd, cwd=ROOT)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("deck", help="deck list (text)")
    ap.add_argument("--write", help="write the 60 card IDs here when everything resolves")
    ap.add_argument("--games", type=int, default=0, help="also play this many matches vs `first`")
    args = ap.parse_args()
    if not CARD_CSV.exists():
        sys.exit(f"{CARD_CSV} not found: run where the competition data is (Railway)")
    header, by_name = load_cards()
    ids, ok = check(parse_list(Path(args.deck).read_text(encoding="utf-8")), header, by_name)
    if not ok:
        print("Deck does not resolve to 60 legal cards; not writing or playing it.")
        return 1
    print("Card IDs: " + " ".join(map(str, ids)))
    if args.write:
        Path(args.write).write_text("\n".join(map(str, ids)) + "\n")
        print(f"Wrote {args.write}")
    if args.games:
        return play(ids, Path(args.deck).stem, args.games)
    return 0


if __name__ == "__main__":
    sys.exit(main())
