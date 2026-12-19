"""Check replay decks, BO3 coverage and runtime search identity before upload."""

import gzip
import json
import re
from collections import Counter, defaultdict
from pathlib import Path


def check_games(run, deck):
    # The Kaggle runner reports game_w and game_l, but only match-level draws.
    matches = defaultdict(dict)
    outcomes = Counter()
    for path in Path(run["replays"]).glob("*.jsonl.gz"):
        filename = re.fullmatch(r"m(\d+)_g(\d+)_aseat([01])\.jsonl\.gz", path.name)
        if not filename:
            raise ValueError(f"Unknown replay name {path.name}")
        match, game, seat = map(int, filename.groups())
        with gzip.open(path, "rt") as stream:
            start = json.loads(next(stream))
            tail = ""
            for line in stream:
                tail = line
            last = json.loads(tail)
        if start["event"] != "start" or sorted(start["decks"][seat]) != deck:
            raise ValueError(f"Wrong deck in {path.name}")
        if (
            last["event"] != "result"
            or last["a_seat"] != seat
            or seat != match % 2
            or last["winner"] not in (0, 1, 2)
        ):
            raise ValueError(f"Invalid result in {path.name}")
        outcome = (
            "draw"
            if last["winner"] == 2
            else "win"
            if last["winner"] == seat
            else "loss"
        )
        matches[match][game] = outcome
        outcomes[outcome] += 1
    if set(matches) != set(range(run["matches"])):
        raise ValueError("Missing match replays")
    results = Counter()
    for games in matches.values():
        if sorted(games) not in ([0, 1], [0, 1, 2]):
            raise ValueError("Incomplete BO3 game sequence")
        tally = Counter(games.values())
        if len(games) == 2 and max(tally["win"], tally["loss"]) < 2:
            raise ValueError("Missing deciding game")
        results[
            "w"
            if tally["win"] > tally["loss"]
            else "l"
            if tally["loss"] > tally["win"]
            else "d"
        ] += 1
    if (
        outcomes["win"] != run["game_w"]
        or outcomes["loss"] != run["game_l"]
        or any(results[k] != run["match_" + k] for k in "wld")
    ):
        raise ValueError("Replays disagree with Kaggle results")
    return outcomes


def check(logs, csv):
    runs = [json.loads(line) for line in (logs / "runs.jsonl").read_text().splitlines()]
    if (
        sorted((r["b"], r["matches"]) for r in runs)
        != [("first", 2)] * 3 + [("random", 3)]
        or len({r["replays"] for r in runs}) != 4
    ):
        raise ValueError("Missing validation groups")
    deck = sorted(map(int, csv.read_text().split()))
    totals = Counter()
    for run in runs:
        if not run["game_s_max"] or run["errors_a"] or run["errors_b"]:
            raise ValueError("Missing timing or game errors")
        totals.update(check_games(run, deck))
    print(
        "Verified Battery deck in", sum(totals.values()), "replayed games", dict(totals)
    )
    stats = Counter()
    with (logs / "kenv.jsonl").open() as stream:
        for line in stream:
            row = json.loads(line)
            if row.get("kind") != "turn_search":
                continue
            if row.get("battery_search_module") != "battery_v114_search":
                raise ValueError("Wrong search module or missing runtime marker")
            if row.get("means") and row.get("confirmation") not in (
                "no challenger",
                "fresh",
            ):
                raise ValueError("Missing confirmation evidence")
            stats[row.get("confirmation", "skip")] += 1
            stats["confirmed"] += int(row.get("confirmed", False))
            stats["pairs"] += row.get("fresh_pairs", 0)
            stats["policy_errors"] += row.get("policy_errors", 0)
    print("Battery search", dict(stats))
    if stats["policy_errors"] or not stats["fresh"] or stats["pairs"] < 2:
        raise ValueError("Insufficient clean confirmation evidence")
    return totals


if __name__ == "__main__":
    check(Path("logs"), Path("decks/battery_v11_4.csv"))
