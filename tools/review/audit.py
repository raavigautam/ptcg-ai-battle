"""Offline audit of complete Railway replay reports. No engine or credentials needed."""

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

from build import read_reports

CARDS = (
    "Mega Lucario ex",
    "Crustle",
    "Mega Lopunny ex",
    "Dragapult ex",
    "Teal Mask Ogerpon ex",
    "Mega Abomasnow ex",
)
PASS = "ended turn with an attack available"


def observe(meta, compact, deck):
    sub, stem, result, end, turns, seat, first, prizes, *_ = meta
    ep, game, _ = stem.split("_")
    pool, steps = compact
    attacks, passes, leads, contacts = [], [], [], []
    last = None
    for i, (t, actor, ctx, opts, picks, board, flags) in enumerate(steps):
        if not t or len(board) != 2:
            continue
        us, them = pool[board[seat]], pool[board[1 - seat]]
        if (
            us.get("prizes") is not None
            and us["prizes"] < them["prizes"]
            and actor >= 0
        ):
            leads.append(t)
        if ctx != "MAIN" or actor != seat:
            continue
        active, target = us.get("active") or {}, them.get("active") or {}
        last = (t, i + 1, us["deck"])
        point = (t, i + 1, active.get("n"), target.get("n"), target.get("hp"))
        if PASS in flags:
            passes.append(point)
        if any(pool[opts[j]].startswith("ATTACK") for j in picks):
            attacks.append(point)
            if target.get("n") == "Crustle" and active.get("n", "").endswith(" ex"):
                contacts.append(point)
    return {
        "sub": sub,
        "episode": ep[2:],
        "game": int(game[1:]) + 1,
        "won": result == "won",
        "end": end,
        "turns": turns,
        "first": first == seat,
        "taken": 6 - prizes[seat],
        "deck": [c for c in CARDS if c in deck],
        "attacks": attacks,
        "passes": passes,
        "lead": min(leads, default=None),
        "contacts": contacts,
        "last": last,
    }


def report(rows):
    for sub in sorted({r["sub"] for r in rows}, reverse=True):
        games = [r for r in rows if r["sub"] == sub]
        print(sub, "games", len(games), "wins", sum(g["won"] for g in games))
        for card in (*CARDS, "Other than Lucario", "Other than Crustle"):
            group = [
                g
                for g in games
                if card in g["deck"]
                or (card == "Other than Lucario" and CARDS[0] not in g["deck"])
                or (card == "Other than Crustle" and CARDS[1] not in g["deck"])
            ]
            scores = defaultdict(Counter)
            for g in group:
                scores[g["episode"]][g["won"]] += 1
            if any(max(c.values()) != 2 for c in scores.values()):
                raise ValueError("Expect complete decisive best-of-three matches")
            losses = [g for g in group if not g["won"]]
            print(
                card,
                "match W/N",
                sum(c[True] == 2 for c in scores.values()),
                len(scores),
                "game W/N",
                len(group) - len(losses),
                len(group),
                "zero-prize losses",
                sum(g["taken"] == 0 for g in losses),
                "deck-out losses",
                sum(g["end"] == "deck ran out" for g in losses),
            )
        for win in (True, False):
            subset = [g for g in games if g["won"] == win]
            print(
                "won" if win else "lost",
                len(subset),
                "pass / lead / no attack",
                sum(bool(g["passes"]) for g in subset),
                sum(bool(g["lead"]) for g in subset),
                sum(not g["attacks"] for g in subset),
            )


def records(root):
    folders = {
        p.name.split("-")[-1]: p for p in (root / "reports").glob("*_kaggle-ladder-*")
    }
    for meta, compact in read_reports(root):
        path = folders[meta[0]] / "games" / (meta[1] + ".html")
        data = json.loads(
            path.read_text().split('id="data">', 1)[1].split("</script>", 1)[0]
        )
        yield observe(meta, compact, {c["n"] for c in data["decks"][1 - meta[5]]})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    rows = list(records(args.root))
    if not rows:
        parser.error("No public games")
    report(rows)
    if args.out:
        args.out.write_text("".join(json.dumps(row) + "\n" for row in rows))
