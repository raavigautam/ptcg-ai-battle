"""Search core for v7: the engine's forward model (cg.api search_begin / search_step).

v7 step 3 (docs/strategy/v7.md, "Step 3 design"): `search()` is the 2-ply selective search
agent/main.py runs at high-leverage decisions: per sampled world (hidden cards drawn from the
leaderboard-deck prior, `opponent_deck()`), each candidate is stepped and rolled out to the
start of our next turn (v6 for us, `generic_choice` for the opponent) and scored by the
6-term board evaluator `evaluate()`. `decision_budget()` holds the game's time budget.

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
from pathlib import Path

try:  # the engine package: on sys.path in run_matches workers and in a Kaggle agent folder
    from cg import api
except ImportError:  # CI without data/: probes do nothing
    api = None
try:  # v8 learned leaf value (numpy); without it evaluate() falls back to the six terms
    import value_model
except ImportError:
    value_model = None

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


# ---------- v7 step 3: board evaluator (6 terms) ----------
# Deck-independent leaf score from the search pilot's score(); v8 replaces it with a learned V(s).
EVAL_W = {"prize": 300.0, "mon_base": 40.0, "mon_hp": 0.5, "mon_energy": 25.0, "bench_mine": 80.0,
          "bench_theirs": 40.0, "hand": 3.0, "hand_cap": 8, "deck_low": 6, "deck": 30.0, "ko_risk": 120.0}
WIN = 10000.0


def _mons(pl: dict) -> list[dict]:
    return [m for m in [*(pl.get("active") or []), *(pl.get("bench") or [])] if m]


def _energies(m: dict) -> int:
    return len(m.get("energyCards") or m.get("energies") or [])


def mon_value(m: dict) -> float:
    w = EVAL_W
    return w["mon_base"] + w["mon_hp"] * (m.get("hp") or 0) + w["mon_energy"] * _energies(m)


def prize_value(m: dict) -> int:
    """Prizes the opponent takes for knocking it out (v6's rule of thumb: ex-sized HP = 2)."""
    return 2 if (m.get("maxHp") or 0) >= 190 else 1


def eval_terms(obs: dict, me: int) -> dict:
    """The six terms for player `me` (positive = good for `me`), from an observation dict."""
    w = EVAL_W
    cur = obs["current"]
    my, op = cur["players"][me], cur["players"][1 - me]
    t = {"prize": w["prize"] * (len(op.get("prize") or []) - len(my.get("prize") or [])),
         "board": sum(mon_value(m) for m in _mons(my)) - sum(mon_value(m) for m in _mons(op)),
         "bench": (-w["bench_mine"] if not [m for m in my.get("bench") or [] if m] else 0.0)
         + (w["bench_theirs"] if not [m for m in op.get("bench") or [] if m] else 0.0),
         "hand": w["hand"] * min(my.get("handCount") or 0, w["hand_cap"]),
         "deck": -w["deck"] * max(0, w["deck_low"] - (my.get("deckCount") or 0)),
         "ko_risk": 0.0}
    act = [m for m in my.get("active") or [] if m]
    if act and act[0].get("maxHp"):
        lost = 1 - (act[0].get("hp") or 0) / act[0]["maxHp"]
        t["ko_risk"] = -w["ko_risk"] * prize_value(act[0]) * max(0.0, lost)
    return t


# v8 (docs/strategy/v8.md, step 3): a non-terminal leaf scores (V - 0.5) * 2 * VALUE_SCALE, V the
# learned P(win) for `me`; decided games stay +/-WIN. AGENT_OFF=value_model (test-only) keeps v7's
# six terms, as does a missing weights file or card table (value_model.get() is None).
VALUE_SCALE = 1000.0
USE_VALUE = "value_model" not in set(filter(None, os.environ.get("AGENT_OFF", "").split(",")))


def heuristic(obs: dict, me: int) -> float:
    """v7's leaf score: +/-WIN for a decided game, else the sum of the six terms."""
    res = obs["current"].get("result", -1)
    if res is not None and res >= 0:
        return 0.0 if res == 2 else (WIN if res == me else -WIN)
    return sum(eval_terms(obs, me).values())


def leaf_model():
    return value_model.get() if value_model is not None and USE_VALUE else None


def evaluate(obs: dict, me: int, leaf: dict | None = None) -> float:
    """Leaf score for player `me`: +/-WIN for a decided game, else the learned value (v8) or,
    without a model, the six terms. `leaf` (optional) counts model leaves, their ms and errors."""
    res = obs["current"].get("result", -1)
    if res is not None and res >= 0:
        return 0.0 if res == 2 else (WIN if res == me else -WIN)
    model = leaf_model()
    if model is not None:
        t = time.perf_counter()
        try:
            v = (model.value(obs, me) - 0.5) * 2 * VALUE_SCALE
            if leaf is not None:
                leaf["n"] = leaf.get("n", 0) + 1
                leaf["ms"] = leaf.get("ms", 0.0) + 1000 * (time.perf_counter() - t)
            return v
        except Exception as e:  # noqa: BLE001 - a bad leaf must never break a move
            if leaf is not None:
                key = f"{type(e).__name__}: {str(e)[:60]}"
                leaf.setdefault("errors", {})[key] = leaf.setdefault("errors", {}).get(key, 0) + 1
    return sum(eval_terms(obs, me).values())


def leaf_score(obs: dict, me: int, leaf: dict | None = None, leaf_fn=None) -> float:
    """`evaluate`, with a v11 leaf scorer tried first on non-terminal leaves (None or an error
    falls back to `evaluate`; errors are counted in `leaf`)."""
    res = obs["current"].get("result", -1) if leaf_fn is not None else None
    if leaf_fn is not None and (res is None or res < 0):
        try:
            v = leaf_fn(obs, me)
            if v is not None:
                if leaf is not None:
                    leaf["chain"] = leaf.get("chain", 0) + 1
                return float(v)
        except Exception as e:  # noqa: BLE001 - a bad leaf must never break a move
            if leaf is not None:
                key = f"leaf_fn {type(e).__name__}: {str(e)[:50]}"
                leaf.setdefault("errors", {})[key] = leaf.setdefault("errors", {}).get(key, 0) + 1
    return evaluate(obs, me, leaf)


def pick(means: dict, v6_index: int, margin: float) -> int:
    """The best candidate by mean score, v6's move unless another beats it by `margin`."""
    best = max(means, key=lambda i: (means[i], i == v6_index))
    return v6_index if means[best] - means[v6_index] < margin else best


# ---------- v7 step 3: opponent deck prior ----------
PRIOR_PATH = Path(__file__).with_name("deck_prior.json")
PRIOR_TOP = 3
_prior: list | None = None


def load_prior(path: Path = PRIOR_PATH) -> list[list[int]]:
    """The leaderboard decks shipped with the agent (tools/build_deck_prior.py); [] if missing."""
    global _prior
    if _prior is None:
        try:
            _prior = [d["ids"] for d in json.loads(path.read_text())["decks"]]
        except (OSError, ValueError, KeyError):
            _prior = []
    return _prior


def overlap(seen: dict, deck: list[int]) -> int:
    """Cards seen (id -> count) that the deck could hold."""
    return sum(min(n, deck.count(c)) for c, n in seen.items())


def opponent_deck(seen: dict, my_deck: list[int], prior: list[list[int]], rng) -> list[int]:
    """A guess at the opponent's 60 cards for one world: one of the PRIOR_TOP prior decks that
    share the most cards with what we have seen of theirs, weighted by that overlap; with no
    overlap, the cards seen plus our deck as filler (the step 0 guess)."""
    scored = sorted(((overlap(seen, d), i) for i, d in enumerate(prior)), reverse=True)[:PRIOR_TOP]
    scored = [(o, i) for o, i in scored if o > 0]
    if not scored:
        return [c for c, n in seen.items() for _ in range(n)] + list(my_deck)
    pick = rng.choices([i for _, i in scored], weights=[o for o, _ in scored])[0]
    return list(prior[pick])


def seen_counts(cur: dict, p: int, me: int) -> dict:
    out: dict = {}
    for c in visible_ids(cur, p, me):
        out[c] = out.get(c, 0) + 1
    return out


# ---------- v7 step 3: time budget ----------
# v7 step 4 (owner, 2026-12-15): ~60-90 s per game on Railway, leaving margin for Kaggle's
# 2 vCPUs. Step 3's A/B measured ~56 searches per game (the step 3 formula assumed 30).
TARGET_S = 75.0  # spread the game's searches over this much charged time
HARD_STOP_S = 400.0  # from here on, no search: v6 plays instantly
BASE_S, MIN_S = 3.0, 0.1  # one search gets at most BASE_S, at least MIN_S (until the hard stop)
EST_SEARCHES, MIN_LEFT = 56, 12  # expected searches per game; never plan for fewer than MIN_LEFT more


def decision_budget(used: float, done: int = 0, scale: float = BUDGET_SCALE) -> float:
    """Seconds for one search when `used` seconds of the game are spent and `done` searches
    have run: what's left of TARGET_S over the searches expected to remain; 0 = don't search."""
    if used >= HARD_STOP_S:
        return 0.0
    left = max(MIN_LEFT, EST_SEARCHES - done)
    return scale * max(MIN_S, min(BASE_S, (TARGET_S - used) / left))


# ---------- v7 step 3: 2-ply selective search ----------
MAX_WORLDS = 64  # step 4: high enough that the time budget, not the cap, ends a search
SEARCH_MARGIN = 40.0


def search(obs: dict, my_deck: list[int], candidates: list[int], v6_index: int, ours_factory,
           budget: float, theirs_fn, rng=None, theirs_policy=None, leaf_fn=None) -> tuple[int, dict]:
    """Pick among `candidates` (option indices; `v6_index` among them) by 2-ply search.

    Per world: fill the hidden cards (opponent's from `theirs_fn()`), search_begin once, step
    each candidate and roll out to the start of our next turn (`ours_factory()` plays us, a
    fresh one per branch; `generic_choice` the opponent), score with `evaluate`. Worlds where
    a candidate couldn't be played are dropped; a candidate the engine refuses is excluded.
    v11 hooks (both optional, defaults keep v7-v9's search): `theirs_policy(deck)` returns the
    opponent's rollout policy for the world's sampled deck (step 3a's move model) instead of
    `generic_choice`; `leaf_fn(obs, me)` scores a non-terminal leaf (the chain's win chance, on
    `evaluate`'s scale) instead of the value model, falling back to it on None or an error.
    Returns (chosen index, info). Any failure returns v6's index; never raises.
    """
    rng = rng or _rng
    info: dict = {"candidates": list(candidates), "v6": v6_index, "worlds": 0, "errors": {},
                  "budget_s": round(budget, 3), "stats": {}}
    t0 = time.perf_counter()
    if api is None or budget <= 0 or len(candidates) < 2:
        info["skipped"] = "no engine" if api is None else "no budget" if budget <= 0 else "one candidate"
        return v6_index, info
    cur = obs["current"]
    me, turn = cur["yourIndex"], cur["turn"]
    totals = dict.fromkeys(candidates, 0.0)
    # v8 step 3 check (log runs only): the same leaves scored by v7's heuristic too
    shadow = LOG_PATH is not None and leaf_model() is not None
    totals_h = dict.fromkeys(candidates, 0.0)
    leaf: dict = {}
    info["leaf"] = leaf
    refused: set = set()
    try:
        obs_cls = api.to_observation_class(obs)
        while info["worlds"] < MAX_WORLDS and time.perf_counter() - t0 < budget:
            opp_deck = theirs_fn()
            guess = guesses(obs, my_deck, opp_deck, rng)
            theirs = generic_choice
            if theirs_policy is not None:
                try:
                    theirs = theirs_policy(opp_deck) or generic_choice
                except Exception:  # noqa: BLE001 - a broken opponent model plays generic
                    info["errors"]["theirs_policy"] = info["errors"].get("theirs_policy", 0) + 1
            root = api.search_begin(obs_cls, *guess, [])
            vals, vals_h = {}, {}
            try:
                for i in candidates:
                    if i in refused:
                        continue
                    if time.perf_counter() - t0 > budget and info["worlds"] > 0:
                        break
                    try:
                        st = api.search_step(root.searchId, [i])
                    except ValueError:  # the engine refuses this line: drop the candidate
                        refused.add(i)
                        continue
                    st = rollout(st, me, turn + 2, (ours_factory(), theirs), info["stats"])
                    leaf_obs = to_dict(st.observation)
                    vals[i] = leaf_score(leaf_obs, me, leaf, leaf_fn)
                    if shadow:
                        vals_h[i] = heuristic(leaf_obs, me)
            finally:
                api.search_end()
            live = [i for i in candidates if i not in refused]
            if all(i in vals for i in live) and live:
                info["worlds"] += 1
                for i in live:
                    totals[i] += vals[i]
                    totals_h[i] += vals_h.get(i, 0.0)
            else:
                break  # out of time mid-world
    except Exception as e:  # noqa: BLE001 - search must never cost a game
        key = f"{type(e).__name__}: {str(e)[:60]}"
        info["errors"][key] = info["errors"].get(key, 0) + 1
        try:
            api.search_end()
        except Exception:  # noqa: BLE001, S110
            pass
        info["ms"] = round(1000 * (time.perf_counter() - t0), 1)
        return v6_index, info
    info["ms"] = round(1000 * (time.perf_counter() - t0), 1)
    n = info["worlds"]
    live = [i for i in candidates if i not in refused]
    if n == 0 or v6_index not in live:
        return v6_index, info
    means = {i: totals[i] / n for i in live}
    info["means"] = {str(i): round(v, 1) for i, v in means.items()}
    best = pick(means, v6_index, SEARCH_MARGIN)
    info["chosen"] = best
    if shadow:
        means_h = {i: totals_h[i] / n for i in live}
        info["means_h"] = {str(i): round(v, 1) for i, v in means_h.items()}
        info["chosen_h"] = pick(means_h, v6_index, SEARCH_MARGIN)
    return best, info


def log_search(rec: dict) -> None:
    """One JSON line per search when SEARCH_SMOKE_LOG is set (local and Railway runs)."""
    _write({"kind": "search", **rec})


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
