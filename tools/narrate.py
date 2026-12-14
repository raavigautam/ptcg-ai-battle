"""Turn a replay (.jsonl.gz from run_matches.py) into a readable turn-by-turn story.

Usage:
  python tools/narrate.py replays/<run>/m0003_g1_aseat0.jsonl.gz
  python tools/narrate.py replays/<run>/m0003_g1_aseat0.jsonl.gz --player 0   # one side only

Card names come from data/EN_Card_Data_R2_full.csv at run time (not stored in git).
"""

import argparse
import csv
import gzip
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OPTION = {0: "NUMBER", 1: "YES", 2: "NO", 3: "CARD", 4: "TOOL_CARD", 5: "ENERGY_CARD", 6: "ENERGY",
          7: "PLAY", 8: "ATTACH", 9: "EVOLVE", 10: "ABILITY", 11: "DISCARD", 12: "RETREAT",
          13: "ATTACK", 14: "END", 15: "SKILL", 16: "SPECIAL_CONDITION"}
AREA = {1: "deck", 2: "hand", 3: "discard", 4: "active", 5: "bench", 6: "prize", 7: "stadium",
        8: "energy", 9: "tool", 10: "pre-evo", 11: "player", 12: "looking"}
CONTEXT = {0: "MAIN", 1: "SETUP_ACTIVE", 2: "SETUP_BENCH", 3: "SWITCH", 4: "TO_ACTIVE", 5: "TO_BENCH",
           7: "TO_HAND", 8: "DISCARD", 22: "ATTACH_TO", 21: "ATTACH_FROM", 35: "ATTACK", 41: "IS_FIRST",
           42: "MULLIGAN", 43: "ACTIVATE"}
ENERGY = "CGRWLPFDMNRT"  # colorless, grass, fire, water, lightning, psychic, fighting, dark, metal, dragon...


def load_cards() -> dict[int, dict]:
    path = ROOT / "data" / "EN_Card_Data_R2_full.csv"
    cards = {}
    if path.exists():
        with open(path, encoding="utf-8-sig") as f:
            for row in csv.DictReader(f):
                try:
                    cards.setdefault(int(row["Card ID"]), row)
                except ValueError:
                    continue
    return cards


CARDS = load_cards()


def name(card_id) -> str:
    row = CARDS.get(card_id)
    return row["Card Name"] if row else f"#{card_id}"


def mon(p) -> str:
    if p is None:
        return "(face down)"
    e = "".join(ENERGY[x] if 0 <= x < len(ENERGY) else "?" for x in p.get("energies", []))
    return f"{name(p['id'])} {p['hp']}/{p['maxHp']}hp [{e or '-'}]"


def board(state, a_seat) -> str:
    out = []
    for i, pl in enumerate(state["players"]):
        who = f"P{i}{'(A)' if i == a_seat else '   '}"
        act = mon(pl["active"][0]) if pl["active"] else "none"
        bench = ", ".join(mon(b) for b in pl["bench"]) or "-"
        out.append(f"   {who} active: {act} | bench: {bench} | prizes left {len(pl['prize'])}"
                   f" | hand {pl['handCount']} | deck {pl['deckCount']}")
    return "\n".join(out)


def describe_option(o, state, me) -> str:
    t = OPTION.get(o["type"], str(o["type"]))
    hand = state["players"][me].get("hand") or []
    if t in ("PLAY", "ATTACH") and o.get("index") is not None and o.get("area", 2) == 2 and o["index"] < len(hand):
        s = f"{t} {name(hand[o['index']]['id'])}"
        if t == "ATTACH":
            s += f" -> {AREA.get(o.get('inPlayArea'), '?')}{o.get('inPlayIndex', '')}"
        return s
    if t == "ATTACK" and o.get("attackId") is not None:
        return f"ATTACK #{o['attackId']}"
    if t == "CARD" and o.get("area") is not None:
        pl = state["players"][o.get("playerIndex", me)]
        area = AREA.get(o["area"], "?")
        idx = o.get("index", 0)
        try:
            if area == "hand":
                return f"CARD {name(pl['hand'][idx]['id'])} (hand)"
            if area == "bench":
                return f"CARD {name(pl['bench'][idx]['id'])} (bench)"
            if area == "active":
                return f"CARD {name(pl['active'][0]['id'])} (active)"
        except (IndexError, TypeError, KeyError):
            pass
        return f"CARD {area}{idx}"
    return t


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("replay")
    ap.add_argument("--player", type=int, default=None, help="only show this seat's decisions")
    args = ap.parse_args()
    with gzip.open(args.replay, "rt") as fh:
        lines = [json.loads(x) for x in fh]
    result = lines[-1]
    print(f"agents {result.get('agents')}  winner: {result['winner']}  (A sits in seat {result.get('a_seat')})")
    last_turn = None
    for ln in lines:
        if ln["event"] == "final":
            print("\n== final")
            print(board(ln["obs"]["current"], result.get("a_seat")))
            for lg in ln["obs"]["logs"]:
                if lg["type"] == 23:
                    print(f"   result log: {lg}")
            continue
        if ln["event"] != "decision":
            if ln["event"] not in ("result", "start"):
                print(f"  !! {ln['event']}: {ln}")
            continue
        obs, p = ln["obs"], ln["player"]
        if args.player is not None and p != args.player:
            continue
        st, sel = obs["current"], obs["select"]
        if st["turn"] != last_turn:
            last_turn = st["turn"]
            print(f"\n== turn {st['turn']} (player {st['yourIndex']} to act)")
            print(board(st, result.get("a_seat")))
        opts = [describe_option(o, st, p) for o in sel["option"]]
        chosen = [opts[i] for i in ln["choice"]]
        ctx = CONTEXT.get(sel["context"], str(sel["context"]))
        if len(opts) > 8:
            shown = ", ".join(opts[:8]) + f", ... ({len(opts)} options)"
        else:
            shown = ", ".join(opts)
        print(f"  P{p} {ctx}: [{shown}] -> {chosen}")
    print(f"\nwinner: player {result['winner']}")


if __name__ == "__main__":
    main()
