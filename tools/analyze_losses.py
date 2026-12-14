"""Tag agent A's lost games in a replay folder and count the reasons.

For every turn A ends (choosing END, or attacking, which also ends the turn), it records
which useful actions were still available but unused. Per game it records how the game
ended and a few board facts.

Usage:
  python tools/analyze_losses.py replays/<run>            # losses only (default)
  python tools/analyze_losses.py replays/<run> --all      # every saved game
  python tools/analyze_losses.py replays/<run> --games 5  # also print per-game tags

The tags are a starting point for error analysis, not a verdict: read narrated games
(tools/narrate.py) to check them and find failures these tags miss.
"""

import argparse
import collections
import csv
import gzip
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLAY, ATTACH, EVOLVE, ABILITY, RETREAT, ATTACK, END = 7, 8, 9, 10, 12, 13, 14
END_REASON = {1: "all prizes taken", 2: "deck ran out", 3: "no Pokémon left in play", 4: "card effect"}


def load_card_types() -> dict[int, str]:
    types = {}
    with open(ROOT / "data" / "EN_Card_Data_R2_full.csv", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            try:
                types.setdefault(int(row["Card ID"]), row["Stage (Pokémon)/Type (Energy and Trainer)"])
            except ValueError:
                continue
    return types


TYPES = load_card_types()


def hand_card_type(option, me_state) -> str | None:
    hand = me_state.get("hand") or []
    i = option.get("index")
    if option.get("area", 2) == 2 and i is not None and i < len(hand):
        return TYPES.get(hand[i]["id"])
    return None


def turn_end_tags(obs, chosen_type) -> list[str]:
    """Tags for the decision that ends A's turn: what useful actions were left unused."""
    st, sel = obs["current"], obs["select"]
    me = st["players"][st["yourIndex"]]
    opts = sel["option"]
    types = {o["type"] for o in opts}
    tags = []
    verb = "attacked" if chosen_type == ATTACK else "ended turn"
    if chosen_type == END and ATTACK in types:
        tags.append("ended turn with an attack available")
    room = len(me["bench"]) < me["benchMax"]
    if room and any(o["type"] == PLAY and hand_card_type(o, me) == "Basic Pokémon" for o in opts):
        tags.append(f"{verb} with a Basic Pokémon left in hand (bench room)")
    if not st["energyAttached"] and any(o["type"] == ATTACH and hand_card_type(o, me) in ("Basic Energy", "Special Energy") for o in opts):
        tags.append(f"{verb} without attaching energy")
    if EVOLVE in types:
        tags.append(f"{verb} without evolving")
    if not st["supporterPlayed"] and any(o["type"] == PLAY and hand_card_type(o, me) == "Supporter" for o in opts):
        tags.append(f"{verb} without playing a Supporter")
    return tags


def analyze(path: Path) -> dict | None:
    with gzip.open(path, "rt") as fh:
        lines = [json.loads(x) for x in fh]
    res = lines[-1]
    a = res.get("a_seat")
    if a is None:
        return None
    g = {"file": path.name, "a_won": res["winner"] == a, "turn_tags": collections.Counter(),
         "a_turns": 0, "a_attacks": 0, "end_reason": "unknown", "bench_sizes": []}
    last_turn = None
    for ln in lines:
        if ln["event"] == "final":
            st = ln["obs"]["current"]
            for lg in ln["obs"]["logs"]:
                if lg["type"] == 23:
                    g["end_reason"] = END_REASON.get(lg.get("reason"), str(lg.get("reason")))
            g["a_prizes_left"] = len(st["players"][a]["prize"])
            g["opp_prizes_left"] = len(st["players"][1 - a]["prize"])
        if ln["event"] != "decision" or ln["player"] != a:
            continue
        obs = ln["obs"]
        st, sel = obs["current"], obs["select"]
        if sel["context"] != 0:  # MAIN decisions only
            continue
        if st["turn"] != last_turn:
            last_turn = st["turn"]
            g["a_turns"] += 1
            g["bench_sizes"].append(len(st["players"][a]["bench"]))
        chosen = [sel["option"][i]["type"] for i in ln["choice"]]
        if chosen and chosen[0] in (END, ATTACK):
            if chosen[0] == ATTACK:
                g["a_attacks"] += 1
            for t in turn_end_tags(obs, chosen[0]):
                g["turn_tags"][t] += 1
    return g


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder")
    ap.add_argument("--all", action="store_true", help="include A's wins")
    ap.add_argument("--games", type=int, default=0, help="print tags for the first N games")
    args = ap.parse_args()

    games = [g for f in sorted(Path(args.folder).glob("*.jsonl.gz")) if (g := analyze(f))]
    if not args.all:
        games = [g for g in games if not g["a_won"]]
    n = len(games)
    print(f"{n} {'games' if args.all else 'lost games'} in {args.folder}\n")

    print("How the game ended:")
    for reason, c in collections.Counter(g["end_reason"] for g in games).most_common():
        print(f"  {c:4d}  {c / n:5.0%}  {reason}")

    print("\nMistakes at the end of A's turns (games with it at least once / total occurrences):")
    games_with, total = collections.Counter(), collections.Counter()
    for g in games:
        for t, c in g["turn_tags"].items():
            games_with[t] += 1
            total[t] += c
    for t, c in games_with.most_common():
        print(f"  {c:4d} games {c / n:5.0%}  ({total[t]:4d} turns)  {t}")

    turns = sum(g["a_turns"] for g in games)
    attacks = sum(g["a_attacks"] for g in games)
    bench = [b for g in games for b in g["bench_sizes"]]
    print(f"\nA attacked on {attacks}/{turns} turns ({attacks / max(turns, 1):.0%});"
          f" average bench size at A's turns {sum(bench) / max(len(bench), 1):.2f}")
    # Each player takes prizes from their own pile, so A's prizes taken = 6 - A's prizes left.
    took = [6 - g["a_prizes_left"] for g in games if "a_prizes_left" in g]
    print(f"prizes A took before losing: average {sum(took) / max(len(took), 1):.2f},"
          f" zero in {sum(1 for t in took if t == 0)} of {len(took)} games")

    for g in games[: args.games]:
        print(f"\n{g['file']}: {g['end_reason']}, A turns {g['a_turns']}, attacks {g['a_attacks']}")
        for t, c in g["turn_tags"].most_common():
            print(f"    {c}x {t}")


if __name__ == "__main__":
    main()
