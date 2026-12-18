"""v11.2: engine plumbing for the v11 agent (docs/strategy/v11.2.md). Not a model: the forward model's handle,
observation conversion, legal-answer checks, hidden-card filling for search_begin, and the search log.

Replaces search_core for the agent; the v9 2-ply search, the v7 board evaluator, the v7 deck prior and the
generic rule player are not carried over. The last resort on any failure is the first legal answer.
"""

import json
import os
import random
from dataclasses import asdict, is_dataclass

try:  # the engine package: on sys.path in run_matches workers and in a Kaggle agent folder
    from cg import api
except ImportError:  # CI without data/
    api = None

LOG_PATH = os.environ.get("SEARCH_SMOKE_LOG")  # local and Railway runs only; Kaggle never sets it
_rng = random.Random()


def first_legal(select) -> list[int]:
    """The first minCount options (at least one if allowed). Works on dicts and dataclasses."""
    get = select.get if isinstance(select, dict) else lambda k: getattr(select, k)
    n = len(get("option"))
    k = max(get("minCount"), min(1, get("maxCount")))
    return list(range(min(k, n)))


def first_legal_obs(obs) -> list[int]:
    return first_legal(obs["select"] if isinstance(obs, dict) else obs.select)


def to_dict(obs):
    """A search state's observation (dataclass) as the dict an agent gets; dicts pass through."""
    return asdict(obs) if is_dataclass(obs) else obs


def is_valid(choice, select: dict) -> bool:
    n = len(select["option"])
    return (isinstance(choice, list) and all(isinstance(i, int) and 0 <= i < n for i in choice)
            and len(set(choice)) == len(choice) and select["minCount"] <= len(choice) <= select["maxCount"])


# ---------- hidden cards ----------

def _ids(cards) -> list[int]:
    return [c["id"] for c in cards or [] if c]


def visible_ids(cur: dict, p: int, me: int) -> list[int]:
    """Cards of player p that player `me` can see: in play, discard, face-up prizes, our own hand, Stadium."""
    pl = cur["players"][p]
    ids = _ids(pl.get("discard")) + _ids(pl.get("prize"))
    for mon in [*(pl.get("active") or []), *(pl.get("bench") or [])]:
        if mon:
            ids += [mon["id"], *_ids(mon.get("energyCards")), *_ids(mon.get("tools")), *_ids(mon.get("preEvolution"))]
    if p == me:
        ids += _ids(pl.get("hand"))
    ids += [c["id"] for c in cur.get("stadium") or [] if c and c.get("playerIndex") == p]
    return ids


def seen_counts(cur: dict, p: int, me: int) -> dict:
    out: dict = {}
    for c in visible_ids(cur, p, me):
        out[c] = out.get(c, 0) + 1
    return out


def unseen(deck: list[int], seen: list[int], rng) -> list[int]:
    left = list(deck)
    for i in seen:
        if i in left:
            left.remove(i)
    rng.shuffle(left)
    return left


def take(pool: list[int], n: int, filler: int) -> tuple[list[int], list[int]]:
    """First n cards of pool (padded with filler if short), and the rest."""
    got = pool[:n]
    return got + [filler] * (n - len(got)), pool[n:]


def guesses(obs: dict, mine: list[int], theirs: list[int], rng):
    """Hidden-card guesses for search_begin, in its argument order."""
    cur = obs["current"]
    me = cur["yourIndex"]
    mp, op = cur["players"][me], cur["players"][1 - me]
    my_left = unseen(mine, visible_ids(cur, me, me), rng)
    op_left = unseen(theirs, visible_ids(cur, 1 - me, me), rng)
    my_fill = max(set(mine), key=mine.count)
    op_fill = max(set(theirs), key=theirs.count)
    your_prize, my_left = take(my_left, sum(1 for c in mp["prize"] if c is None), my_fill)
    your_deck, _ = take(my_left, mp["deckCount"], my_fill)
    opp_hand, op_left = take(op_left, op["handCount"], op_fill)
    opp_prize, op_left = take(op_left, sum(1 for c in op["prize"] if c is None), op_fill)
    opp_deck, _ = take(op_left, op["deckCount"], op_fill)
    return your_deck, your_prize, opp_deck, opp_prize, opp_hand


def fallback_opp_deck(seen: dict, my_deck: list[int]) -> list[int]:
    """Their list when the deck belief has none: the cards they have shown, filled up with our own list."""
    shown = [c for c, n in seen.items() for _ in range(n)]
    return (shown + list(my_deck))[:60]


# ---------- log ----------

def log_search(rec: dict) -> None:
    """One JSON line per search when SEARCH_SMOKE_LOG is set (local and Railway runs)."""
    if LOG_PATH:
        with open(LOG_PATH, "a") as f:
            f.write(json.dumps({"kind": "search", **rec}) + "\n")
