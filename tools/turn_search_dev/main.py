"""v11 step 4 dev harness: v9's policy with agent/turn_search.py on top (eval only, never submitted).

Measures what step 4 needs before the v11 agent (agent/main.py, owned by the build agent) wires the
search in: decisions per game, searches per turn, cost per world and per leaf, how often the search
changes the policy's move. `scripts/turn_search_smoke.sh` assembles a folder: agents/v9's files,
agents/v9/main.py copied as `v9_main.py`, this file as `main.py`, agent/turn_search.py and the card table.

It builds the same `ctx` the build agent's main.py will (docs/strategy/v11.md, step 4 interface):
ours / ours_probs from v9's policy, theirs_for from step 3a's move models when MOVE_MODELS names their
folder (else the generic policy), the opponent's list from v9's deck prior, the value model at leaves
(no chain yet). Every decision of ours is logged to SEARCH_SMOKE_LOG as {"kind": "turn_search", ...}.

Budget per decision (seconds, before SEARCH_BUDGET_SCALE): (TARGET - used) / max(MIN_LEFT, EST - done),
clamped to [MIN_S, MAX_S]; none after HARD_STOP of charged time in the game.
"""

import json
import os
import random
import sys
import time
from types import SimpleNamespace

import search_core
import turn_search
import v9_main as base

LAST_REASON = ""
LAST_SEARCH = None
LAST_PREDICTION = None

TARGET, HARD_STOP, MIN_S, MAX_S, EST, MIN_LEFT = 300.0, 450.0, 0.2, 8.0, 60, 12
SCALE = float(os.environ.get("SEARCH_BUDGET_SCALE", "1"))
LOG = os.environ.get("SEARCH_SMOKE_LOG")
_game = {"round": None, "turn": None, "clock": 0.0, "done": 0, "n": 0}
_inst = f"{random.getrandbits(32):08x}"
_rng = random.Random()
_moves = {}


def _move_policy():
    """Step 3a's MovePolicy over MOVE_MODELS (tools/move_policy.py), or None."""
    path = os.environ.get("MOVE_MODELS")
    if not path:
        return None
    if "mp" not in _moves:
        try:
            tools = os.path.join(os.environ.get("REPO_ROOT", os.getcwd()), "tools")
            sys.path.insert(0, tools)
            import move_policy
            _moves["mp"] = move_policy.MovePolicy(path)
        except Exception as e:  # noqa: BLE001
            _moves["mp"] = None
            _moves["error"] = f"{type(e).__name__}: {e}"
    return _moves["mp"]


def budget() -> float:
    if _game["clock"] >= HARD_STOP:
        return 0.0
    left = max(MIN_LEFT, EST - _game["done"])
    return SCALE * max(MIN_S, min(MAX_S, (TARGET - _game["clock"]) / left))


def _new_game(cur: dict) -> None:
    rnd, turn = cur.get("round"), cur.get("turn")
    if (rnd is not None and _game["round"] is not None and rnd != _game["round"]) or (
            _game["turn"] is not None and turn is not None and turn < _game["turn"]):
        _game.update(clock=0.0, done=0, n=_game["n"] + 1)
        turn_search.new_game()
    _game["round"], _game["turn"] = rnd, turn


def ours_probs(d: dict):
    m = base.policy()
    if m is None or not base.policy_features.learnable(d):
        return None
    return [float(x) for x in m.probs(d)]


def agent(obs, configuration=None):
    global LAST_REASON, LAST_SEARCH, LAST_PREDICTION
    LAST_SEARCH = LAST_PREDICTION = None
    if obs.get("select") is None:
        _game.update(round=None, turn=None, clock=0.0, done=0)
        turn_search.new_game()
        deck = base.agent(obs, configuration)
        LAST_REASON = "deck"
        return deck
    t0 = time.perf_counter()
    sel = obs["select"]
    choice, reason = None, ""
    try:
        cur = obs.get("current") or {}
        _new_game(cur)
        choice, reason = base.choose(obs)
        if not base.is_valid(choice, sel):
            choice, reason = base.fallback(obs), "generic"
        base.note_seen(obs)
        b = budget()
        deck = base.read_deck(configuration)
        seen = dict(base._MATCH["opp_seen"])
        prior = search_core.load_prior()
        mp = _move_policy()
        ctx = SimpleNamespace(
            me=cur.get("yourIndex"), my_deck=deck, default=list(choice), ranking=base.policy_rank(obs),
            ours=base.ours_policy, ours_probs=ours_probs,
            theirs_for=(mp.policy_for if mp is not None else None),
            sample_opp_deck=lambda rng: search_core.opponent_deck(seen, deck, prior, rng),
            rng=_rng, deadline=t0 + max(b, 0.0) + 0.05)
        found, info = turn_search.decide(obs, ctx, b)
        if "skipped" not in info:
            _game["done"] += 1
        if found is not None and base.is_valid(found, sel):
            if found != choice:
                reason = f"turn search: {found} over {reason}'s {choice}"
            choice = found
            LAST_PREDICTION = info.get("prediction")
            LAST_SEARCH = {k: info.get(k) for k in ("cands", "means", "chosen", "worlds")}
        if LOG:
            rec = {"kind": "turn_search", "inst": _inst, "game": _game["n"], "turn": cur.get("turn"),
                   "round": cur.get("round"), "context": sel.get("context"), "options": len(sel["option"]),
                   "multi": sel.get("maxCount", 1) > 1, "clock_s": round(_game["clock"], 3),
                   "budget": round(b, 3), "move_models": mp is not None, "move_error": _moves.get("error"),
                   **{k: v for k, v in info.items() if k != "plan"}, "plan_len": len(info.get("plan") or [])}
            with open(LOG, "a") as f:
                f.write(json.dumps(rec, default=str) + "\n")
        LAST_REASON = reason
        return choice
    except Exception as e:  # noqa: BLE001 - never lose a match to the harness
        LAST_REASON = f"harness error {type(e).__name__}: {e}"
        return choice if choice is not None and base.is_valid(choice, sel) else base.safe_default(sel)
    finally:
        _game["clock"] += time.perf_counter() - t0
