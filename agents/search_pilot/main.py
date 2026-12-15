"""Search pilot: plays any deck through the engine's forward model (evals only).

Used by scripts/ladder.sh (PILOT=search) to play the opponent decks in decks/pool/, so the
ladder's opponents play their own deck's plan instead of always taking the first option.
Spec and results: evals/2026-12-14_search-pilot.md. How the search API is called:
docs/game-rules.md (Lookahead).

At a decision with one pick and two or more options (from turn 1 on):
1. For each option, run ROLLOUTS simulations. Each fills the hidden cards (our deck and
   face-down prizes, the opponent's deck, prizes and hand) with a fresh shuffle of the
   cards not yet seen, from deck.csv and opp_deck.csv next to this file. Hidden cards
   and the engine's own coin flips differ per run, so the results are averaged.
2. In each simulation, take the option, then both players play the shared core's generic
   policy (search_core.generic_choice: evolve, play, attach, Ability, attack, end; v7 step 2)
   until the start of our next turn (so the opponent's reply counts), or the game ends.
   SEARCH_ROLLOUT_POLICY=first restores v1 of this pilot (first options).
3. Score the end position with deck-independent terms (score()); pick the best average.
Other decisions (setup, multi-card picks) use the generic policy too (first options without
search_core.py next to this file; scripts/ladder.sh copies agent/search_core.py there).
Any error or a missing engine falls back to the first options; it never loses on a bug.

Kaggle loading rules apply (exec in an empty namespace, the agent is the last callable,
imports at the top); see agents/pilot/main.py.
"""

import os
import random
import time

try:  # the engine package: on sys.path in run_matches workers and in a Kaggle agent folder
    from cg import api
except ImportError:  # CI without data/: always take the first options
    api = None
try:  # v7 shared search core (agent/search_core.py, copied here by scripts/ladder.sh)
    import search_core
except ImportError:
    search_core = None

KAGGLE_AGENT_DIR = "/kaggle_simulations/agent"
ROLLOUTS = int(os.environ.get("SEARCH_ROLLOUTS", "3"))
TIME_BUDGET = float(os.environ.get("SEARCH_BUDGET", "0.5"))  # seconds per decision
MAX_STEPS = 300
GENERIC = os.environ.get("SEARCH_ROLLOUT_POLICY", "generic") != "first"

LAST_REASON = ""
_decks: dict = {}
_rng = random.Random()


def deck_folders(configuration) -> list[str]:
    folders = []
    raw_path = (configuration or {}).get("__raw_path__") if hasattr(configuration, "get") else None
    if isinstance(raw_path, str):
        folders.append(os.path.dirname(os.path.abspath(raw_path)))
    if "__file__" in globals():
        folders.append(os.path.dirname(os.path.abspath(globals()["__file__"])))
    return [*folders, KAGGLE_AGENT_DIR, os.getcwd()]


def read_ids(name: str, configuration=None) -> list[int] | None:
    """Card IDs from `name` (deck.csv or opp_deck.csv) next to this file; None if missing."""
    if name not in _decks:
        _decks[name] = None
        for folder in deck_folders(configuration):
            path = os.path.join(folder, name)
            if os.path.exists(path):
                with open(path) as f:
                    ids = [int(x) for x in f.read().split() if x.strip()]
                if len(ids) != 60:
                    raise ValueError(f"{path} has {len(ids)} cards, expected 60")
                _decks[name] = ids
                break
    return _decks[name]


def safe_default(select) -> list[int]:
    """The first minCount options (at least one if allowed). Works on dicts and dataclasses."""
    get = select.get if isinstance(select, dict) else lambda k: getattr(select, k)
    n = len(get("option"))
    k = max(get("minCount"), min(1, get("maxCount")))
    return list(range(min(k, n)))


def is_valid(choice, select: dict) -> bool:
    n = len(select["option"])
    return (
        isinstance(choice, list)
        and all(isinstance(i, int) and 0 <= i < n for i in choice)
        and len(set(choice)) == len(choice)
        and select["minCount"] <= len(choice) <= select["maxCount"]
    )


# ---------- hidden cards ----------

def _ids(cards) -> list[int]:
    return [c["id"] for c in cards or [] if c]


def visible_ids(cur: dict, p: int, me: int) -> list[int]:
    """Cards of player p that we can see: in play, discard, face-up prizes, our hand."""
    pl = cur["players"][p]
    ids = _ids(pl.get("discard")) + _ids(pl.get("prize"))
    for mon in [*(pl.get("active") or []), *(pl.get("bench") or [])]:
        if mon:
            ids += [mon["id"], *_ids(mon.get("energyCards")), *_ids(mon.get("tools")),
                    *_ids(mon.get("preEvolution"))]
    if p == me:
        ids += _ids(pl.get("hand"))
    ids += [c["id"] for c in cur.get("stadium") or [] if c and c.get("playerIndex") == p]
    return ids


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


# ---------- evaluation ----------

def mon_value(m) -> float:
    return 40 + 0.5 * m.hp + 25 * len(m.energies)


def score(o, me: int) -> float:
    """Deck-independent value of a position for player `me` (higher is better)."""
    c = o.current
    if c.result >= 0:
        return 0.0 if c.result == 2 else (10000.0 if c.result == me else -10000.0)
    my, op = c.players[me], c.players[1 - me]
    s = 300.0 * (len(op.prize) - len(my.prize))  # prizes still to take: fewer is better
    s += sum(mon_value(m) for m in [*my.active, *my.bench] if m)
    s -= sum(mon_value(m) for m in [*op.active, *op.bench] if m)
    if not my.bench:
        s -= 80  # one knockout from losing on an empty board
    if not op.bench:
        s += 40
    s += 3 * min(my.handCount, 8)
    if my.deckCount < 6:
        s -= 30 * (6 - my.deckCount)
    return s


# ---------- search ----------

def rollout(obs_cls, guess, first_choice: list[int], me: int, turn: int) -> float:
    st = api.search_begin(obs_cls, *guess, [])
    st = api.search_step(st.searchId, first_choice)
    if GENERIC and search_core is not None:
        g = search_core.generic_choice
        return score(search_core.rollout(st, me, turn + 2, (g, g)).observation, me)
    for _ in range(MAX_STEPS):
        o = st.observation
        if o.current.result >= 0 or o.select is None or o.current.turn >= turn + 2:
            break
        st = api.search_step(st.searchId, safe_default(o.select))
    return score(st.observation, me)


def search(obs: dict, configuration) -> tuple[list[int], str]:
    sel = obs["select"]
    cur = obs["current"]
    mine = read_ids("deck.csv", configuration)
    theirs = read_ids("opp_deck.csv", configuration) or mine
    obs_cls = api.to_observation_class(obs)
    me, turn = cur["yourIndex"], cur["turn"]
    n = len(sel["option"])
    totals, counts = [0.0] * n, [0] * n
    t0 = time.perf_counter()
    try:
        for _k in range(ROLLOUTS):
            guess = guesses(obs, mine, theirs, _rng)
            for i in range(n):
                if time.perf_counter() - t0 > TIME_BUDGET and all(counts):
                    break
                try:
                    totals[i] += rollout(obs_cls, guess, [i], me, turn)
                    counts[i] += 1
                except ValueError:
                    pass  # the engine refused this line: skip it
                api.search_end()
    finally:
        api.search_end()
    scored = [(totals[i] / counts[i], i) for i in range(n) if counts[i]]
    if not scored:
        return safe_default(sel), "first option (no search result)"
    best_val, best = max(scored)
    return [best], f"search {best} ({best_val:.0f}, {sum(counts)} rollouts)"


def choose(obs: dict, configuration=None) -> tuple[list[int], str]:
    sel = obs["select"]
    single = sel["maxCount"] == 1 and sel["minCount"] <= 1
    if (api is None or not obs.get("search_begin_input") or obs["current"]["turn"] < 1
            or not single or len(sel["option"]) < 2):
        if GENERIC and search_core is not None:
            return search_core.generic_choice(obs), "generic policy"
        return safe_default(sel), "first option"
    return search(obs, configuration)


def agent(obs: dict, configuration=None) -> list[int]:
    global LAST_REASON
    if obs.get("select") is None:
        LAST_REASON = "deck"
        return read_ids("deck.csv", configuration)

    select = obs["select"]
    try:
        choice, reason = choose(obs, configuration)
        if is_valid(choice, select):
            LAST_REASON = reason
            return choice
        LAST_REASON = f"fallback: invalid choice {choice!r} from '{reason}'"
    except Exception as e:  # noqa: BLE001 - never lose a match to a bug
        LAST_REASON = f"fallback: {type(e).__name__}: {e}"
    return safe_default(select)
