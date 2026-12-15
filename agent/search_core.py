"""Search core for v7: the engine's forward model (cg.api search_begin / search_step).

Step 0 of v7 (docs/strategy/v7.md, "Smoke test"): `probe()` runs real searches from the live
position and records what they cost, without changing the move. agent/main.py still plays
v6's choice; it calls probe() after choosing, so a search bug can't change play, and any
damage a search does to the live game shows up as errors or broken games in stage 3.

What one probe does, at a decision with one pick and 2+ options (turn >= 1):
1. Fill the hidden cards (our deck and face-down prizes, the opponent's deck, prizes and
   hand) with a shuffle of the cards not yet seen. The opponent's list isn't known yet: the
   smoke test uses the opponent's visible cards plus our own deck as filler (v7 proper uses
   the leaderboard-deck prior).
2. search_begin once, then step every option from that same root (branching), and roll each
   branch forward with the first options to the start of our next turn, so the opponent's
   reply is simulated too. Stops adding branches after BUDGET seconds.
3. search_end in a finally block, always.

Records (one JSON line per probe) go to the file named by SEARCH_SMOKE_LOG when it is set
(local and Railway runs only; on Kaggle it is unset and nothing is written). Read them with
tools/search_smoke_report.py.

How the API is called: docs/game-rules.md (Lookahead).
"""

import json
import os
import random
import time
from dataclasses import asdict, is_dataclass

try:  # the engine package: on sys.path in run_matches workers and in a Kaggle agent folder
    from cg import api
except ImportError:  # CI without data/: probes do nothing
    api = None

LOG_PATH = os.environ.get("SEARCH_SMOKE_LOG")
# Test-only: scales every search time budget (e.g. 0.1 for fast A/Bs; v7.md, step 1).
# Kaggle never sets it, so a submission always searches with the full budget.
BUDGET_SCALE = float(os.environ.get("SEARCH_BUDGET_SCALE", "1"))
BUDGET = float(os.environ.get("SEARCH_SMOKE_BUDGET", "0.25")) * BUDGET_SCALE  # seconds per probe
MAX_STEPS = 300

_rng = random.Random()
_once: dict = {}


def safe_default_dict(obs: dict) -> list[int]:
    """First-options policy on an observation dict (the smoke test's default)."""
    return safe_default(obs["select"])


def safe_default(select) -> list[int]:
    """The first minCount options (at least one if allowed). Works on dicts and dataclasses."""
    get = select.get if isinstance(select, dict) else lambda k: getattr(select, k)
    n = len(get("option"))
    k = max(get("minCount"), min(1, get("maxCount")))
    return list(range(min(k, n)))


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


# ---------- policies and rollouts (v7 step 2) ----------
# Engine API constants (docs/game-rules.md; the same numbers agent/main.py uses).
T_PLAY, T_ATTACH, T_EVOLVE, T_ABILITY, T_RETREAT, T_ATTACK, T_END = 7, 8, 9, 10, 12, 13, 14
X_MAIN, X_SETUP_BENCH, X_TO_BENCH, X_TO_HAND, X_PICK_FROM_DECK = 0, 2, 5, 7, 22
X_ATTACH_TARGET = 21
A_ACTIVE = 4
MAIN_ORDER = (T_EVOLVE, T_PLAY, T_ATTACH, T_ABILITY, T_ATTACK, T_END)  # never retreats
TAKE_ALL = {X_SETUP_BENCH, X_TO_BENCH, X_TO_HAND, X_PICK_FROM_DECK}  # bench / search: as many as allowed


def to_dict(obs):
    """A search state's observation (dataclass) as the dict an agent gets; dicts pass through."""
    return asdict(obs) if is_dataclass(obs) else obs


def is_valid(choice, select: dict) -> bool:
    n = len(select["option"])
    return (isinstance(choice, list) and all(isinstance(i, int) and 0 <= i < n for i in choice)
            and len(set(choice)) == len(choice) and select["minCount"] <= len(choice) <= select["maxCount"])


def generic_choice(obs: dict) -> list[int]:
    """A cheap, deck-agnostic policy for the side our rules can't play (the opponent).

    Main phase: evolve, play a card, attach, use an Ability, attack (the last attack offered,
    usually the stronger one), end; never retreats. Energy goes to the Active when the
    engine asks where. Bench and search picks take as many cards as allowed; other
    multi-card picks (discards, costs) take as few as allowed; other single picks, the first.
    """
    sel = obs["select"]
    opts = sel["option"]
    n, lo, hi = len(opts), sel["minCount"], sel["maxCount"]
    ctx = sel.get("context")
    if ctx == X_MAIN and hi == 1:
        for t in MAIN_ORDER:
            idx = [i for i, o in enumerate(opts) if o.get("type") == t]
            if idx:
                return [idx[-1] if t == T_ATTACK else idx[0]]
        return safe_default(sel)
    if hi <= 1:
        if ctx == X_ATTACH_TARGET:
            act = [i for i, o in enumerate(opts) if o.get("area") == A_ACTIVE]
            if act:
                return [act[0]]
        return safe_default(sel)
    k = hi if ctx in TAKE_ALL else lo
    return list(range(max(lo, min(k, n, hi))))


def rollout(st, me: int, stop_turn: int, policies, stats: dict | None = None, max_steps: int = MAX_STEPS):
    """Step a search state until the game ends, nothing is asked, or turn `stop_turn` starts.

    `policies` = (ours, theirs): each takes the observation dict of the player to act and
    returns option indices. A policy that raises or answers invalidly is replaced by the
    first options for that step (counted in `stats`). Returns the last state.
    """
    stats = stats if stats is not None else {}
    for _ in range(max_steps):
        o = st.observation
        if o.current.result >= 0 or o.select is None or o.current.turn >= stop_turn:
            break
        d = to_dict(o)
        side = 0 if d["current"]["yourIndex"] == me else 1
        stats["decisions"] = stats.get("decisions", [0, 0])
        stats["decisions"][side] += 1
        try:
            choice = policies[side](d)
        except Exception:  # noqa: BLE001 - a policy bug must not end the search
            choice = None
            stats["policy_errors"] = stats.get("policy_errors", 0) + 1
        if not is_valid(choice, d["select"]):
            if choice is not None:
                stats["invalid"] = stats.get("invalid", 0) + 1
            choice = safe_default(d["select"])
        st = api.search_step(st.searchId, choice)
        stats["steps"] = stats.get("steps", 0) + 1
    return st


# ---------- smoke probe ----------

def loaded_engines() -> list[str]:
    """Paths of every libcg library mapped into this process (Linux only)."""
    try:
        with open("/proc/self/maps") as f:
            return sorted({ln.split()[-1] for ln in f if "libcg" in ln})
    except OSError:
        return []


def _write(rec: dict) -> None:
    if LOG_PATH:
        with open(LOG_PATH, "a") as f:
            f.write(json.dumps(rec) + "\n")


def probe(obs: dict, my_deck: list[int], context: dict, ours_factory=None, root_check=None,
          memory_check=None) -> dict | None:
    """Search from the live position and record the cost; never changes the move.

    `context` carries the caller's match-memory facts (instance id, deck requests, rounds
    seen), so the report can tell whether module state lasts across games of a match.
    `ours_factory()` makes our side's rollout policy, once per branch so each branch keeps its
    own memory (default: first options); the opponent always plays `generic_choice`.
    `root_check(obs_dict)` returns whether our rules choose the same move from the observation
    rebuilt from the engine's dataclass (step 2's statelessness check);
    `memory_check()` whether the caller's live memory is unchanged after the search.
    """
    sel = obs.get("select")
    cur = obs.get("current")
    if (api is None or not sel or not cur or not obs.get("search_begin_input")
            or cur.get("turn", 0) < 1 or sel["maxCount"] != 1 or sel["minCount"] > 1
            or len(sel["option"]) < 2):
        return None
    me, turn = cur["yourIndex"], cur["turn"]
    theirs = visible_ids(cur, 1 - me, me) + list(my_deck)
    rec = {"ctx": context, "turn": turn, "round": cur.get("round"), "options": len(sel["option"]),
           "branches": 0, "steps": 0, "errors": {}, "rollout_ms": [], "policy": "rules" if ours_factory else "first"}
    rstats: dict = {}
    if not _once:
        _once["engines"] = loaded_engines()
        rec["engines"] = _once["engines"]
        rec["api_file"] = getattr(api, "__file__", None)
    t0 = time.perf_counter()
    try:
        obs_cls = api.to_observation_class(obs)
        if root_check is not None:
            tc = time.perf_counter()
            rec["root_same"] = bool(root_check(to_dict(obs_cls)))
            rec["root_check_ms"] = round(1000 * (time.perf_counter() - tc), 3)
        guess = guesses(obs, my_deck, theirs, _rng)
        tb = time.perf_counter()
        root = api.search_begin(obs_cls, *guess, [])
        rec["begin_ms"] = round(1000 * (time.perf_counter() - tb), 3)
        for i in range(len(sel["option"])):
            if time.perf_counter() - t0 > BUDGET:
                break
            tr = time.perf_counter()
            try:
                st = api.search_step(root.searchId, [i])
                rec["steps"] += 1
                before = rstats.get("steps", 0)
                policies = (ours_factory() if ours_factory else safe_default_dict, generic_choice)
                rollout(st, me, turn + 2, policies, rstats)
                rec["steps"] += rstats.get("steps", 0) - before
                rec["branches"] += 1
                rec["rollout_ms"].append(round(1000 * (time.perf_counter() - tr), 3))
            except ValueError as e:  # the engine refused this line
                key = f"ValueError: {str(e)[:60]}"
                rec["errors"][key] = rec["errors"].get(key, 0) + 1
    except Exception as e:  # noqa: BLE001 - recorded, never raised into the game
        key = f"{type(e).__name__}: {str(e)[:60]}"
        rec["errors"][key] = rec["errors"].get(key, 0) + 1
    finally:
        try:
            api.search_end()
        except Exception as e:  # noqa: BLE001
            rec["errors"][f"search_end {type(e).__name__}"] = 1
    rec["total_ms"] = round(1000 * (time.perf_counter() - t0), 3)
    rec["rollout_stats"] = {k: v for k, v in rstats.items() if k != "steps"}
    if memory_check is not None:
        rec["memory_same"] = bool(memory_check())
    _write(rec)
    return rec
