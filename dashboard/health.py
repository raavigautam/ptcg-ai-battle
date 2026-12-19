"""Descriptive ladder diagnostics. Keep match and saved-game denominators separate."""

from collections import Counter
from math import sqrt

AUDIT = "20261219-065200_0af82c09-5486-4e"
PASS = "ended turn with an attack available"
CASES = [
    (
        "ep131115366_g1_",
        135,
        13,
        "Was Boss’s Orders worth giving up the Makuhita target?",
        "Check the Energy and retreat cost before promoting Mega Lopunny ex. The opponent took three Prizes next turn.",
    ),
    (
        "ep131105350_g0_",
        59,
        7,
        "Could we knock out the 30 HP Drakloak?",
        "Attack #1225 was available. Check effects before calling this a missed knockout. Compare step 80.",
    ),
    (
        "ep131111822_g0_",
        99,
        10,
        "Was there a way around Crustle?",
        "Look for a legal retreat, a non-ex attacker or a gust target. This game ended by deck-out.",
    ),
]


def wilson(w, n):
    if not n:
        return None
    z = 1.96
    p = w / n
    center = p + z * z / (2 * n)
    width = z * sqrt((p * (1 - p) + z * z / (4 * n)) / n)
    return tuple(
        round(100 * x / (1 + z * z / n), 1) for x in (center - width, center + width)
    )


def signal(game, key):
    if key == "pass":
        return PASS in game.get("tags", {})
    if key == "deck":
        return game.get("end") == "deck ran out"
    if key == "zero":
        prizes = game.get("prizes")
        seat = game.get("a_seat")
        if seat in (0, 1) and prizes and len(prizes) == 2 and prizes[seat] is not None:
            return prizes[seat] == 6
        return None
    return False


def summarize(records, games):
    public = {
        str(r["episode"]): r
        for r in records
        if str(r.get("type", "")).upper().endswith("PUBLIC")
    }
    errors = sum(r.get("our_status") not in ("DONE", None) for r in public.values())
    valid = {
        k: r
        for k, r in public.items()
        if r.get("our_status") == "DONE"
        and r.get("result") in ("won", "lost", "draw")
        and all(x == "DONE" for x in r.get("statuses") or [])
    }
    counts = Counter(r["result"] for r in valid.values())
    n = len(valid)
    rows = [g for g in games if g["stem"].split("_")[0][2:] in valid]
    losses = [g for g in rows if g["result"] == "lost"]
    wins = [g for g in rows if g["result"] == "won"]
    return {
        "w": counts["won"],
        "l": counts["lost"],
        "d": counts["draw"],
        "n": n,
        "rate": round(100 * counts["won"] / n, 1) if n else None,
        "interval": wilson(counts["won"], n),
        "errors": errors,
        "excluded": len(records) - n,
        "incomplete": len(public) - n,
        "losses": len(losses),
        "wins": len(wins),
        "passes": sum(signal(g, "pass") for g in losses),
        "winpasses": sum(signal(g, "pass") for g in wins),
        "zero": sum(signal(g, "zero") is True for g in losses),
        "known": sum(signal(g, "zero") is not None for g in losses),
        "deck": sum(
            signal(g, "deck") for g in losses if g.get("end") not in (None, "unknown")
        ),
        "ends": sum(g.get("end") not in (None, "unknown") for g in losses),
        "cases": [
            (g["stem"], *case[1:])
            for case in CASES
            for g in losses
            if g["stem"].startswith(case[0])
        ],
        "ids": set(valid),
    }


def trade(steps, i, seat):
    """Use turn boundaries, not player prompts, since selection can switch players."""
    start = steps[i]
    t = start.get("t")
    if (
        seat not in (0, 1)
        or start.get("p") != seat
        or not t
        or start.get("ctx") != "MAIN"
    ):
        return None
    points = [start]
    for turn in (t + 1, t + 2):
        step = next(
            (
                s
                for s in steps[i + 1 :]
                if s.get("t") == turn and s.get("ctx") == "MAIN"
            ),
            None,
        )
        if not step or step.get("p") != (seat + turn - t) % 2:
            return None
        points.append(step)
    if any(
        len(p.get("b", [])) != 2 or any(b.get("prizes") is None for b in p["b"])
        for p in points
    ):
        return None

    def delta(j):
        side = (seat + j) % 2
        return points[j]["b"][side]["prizes"] - points[j + 1]["b"][side]["prizes"]

    return delta(0), delta(1)
