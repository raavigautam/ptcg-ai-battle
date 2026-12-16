"""PTCG agent entry point (Kaggle `cabt` environment). v9: policy prior + 2-ply search, generic fallback.

v9 (docs/strategy/v9.md, owner 2026-12-16): the deck is the Teal Mask Ogerpon ex / Mega
Kangaskhan ex toolbox (docs/deck.md), and no card-specific rules are left. At every single pick
the learned policy prior (policy_model.py, policy_weights.npz, trained on top Kaggle players of
this deck) chooses the move; at high-leverage single picks a 2-ply search through the engine's
forward model (search_core.py, scored by the v8 value model) may replace it. Everything else,
and every pick when the policy is missing, switched off (AGENT_OFF=policy_model) or fails, is
played by `search_core.generic_choice`, a small deck-agnostic fallback. v6's Metagross rules
are kept, frozen, in agents/v8.

Kaggle calls `agent(obs)` once per decision:
- First call of each match (best of 3; the module lasts all three games): `obs["select"]` is
  None and the agent returns its 60-card deck.
- After that: return a list of option indices for `obs["select"]["option"]`, of length
  between `minCount` and `maxCount`, with no duplicates.

Any invalid answer or exception loses the whole best-of-3 match, so `agent()` always
falls back to a valid answer.

How Kaggle loads this file (kaggle_environments/agent.py), and what it means here:
- It runs the source with exec() in an empty namespace: no __file__, no __name__.
- The agent is the LAST function or class defined in the file, so `agent` must stay last.
- This folder is on sys.path only while the file loads, so import everything at the top,
  never inside agent().
- It calls agent(obs, configuration), and configuration["__raw_path__"] is this file's path.

This file reads the observation as a plain dict and doesn't import the engine's `cg`
package, so it loads on CI without `data/`.
"""

import os
import random
import time

try:  # v7 search core, next to this file (agent/search_core.py)
    import search_core
except ImportError:
    search_core = None
try:  # v9 policy prior (numpy), next to this file; absent on CI without numpy
    import policy_features
    import policy_model
except ImportError:
    policy_features = policy_model = None

KAGGLE_AGENT_DIR = "/kaggle_simulations/agent"

# Why the last move was chosen. The local match runner writes it into replays.
LAST_REASON = ""
# The search run for the last move (candidates, mean leaf scores, the default move), or None.
# tools/run_matches.py keeps it in the replay as the teacher for tools/train_deck_policy.py.
LAST_SEARCH = None

# Answer to "go first?" (v2 measured going first as better: 57.2% ± 3.1%).
GO_FIRST = True

_deck_cache = None

# Parts switched off, for A/B tests only (policy_model, policy_multi, policy_count, policy_rollout,
# search, round_reset).
# Kaggle never sets it, so a submission always runs everything.
OFF = set(filter(None, os.environ.get("AGENT_OFF", "").split(",")))

# Option types and decision contexts (docs/game-rules.md).
T_YES, T_NO, T_ATTACK = 1, 2, 13
X_MAIN, X_SWITCH, X_TO_ACTIVE, X_TARGET, X_ATTACH_TARGET, X_GO_FIRST = 0, 3, 4, 15, 21, 41

# Memory: our search clock per game. Kaggle keeps this module for all three games of a match,
# so it resets on a new `current.round` or the turn counter going back (v7 `round_reset`).
PER_GAME = {"turn": None, "clock": 0.0, "searches": 0}
_memory = {**PER_GAME, "round": None}


def deck_folders(configuration) -> list[str]:
    """Where deck.csv may be: next to this file (however it was loaded), Kaggle's dir, cwd."""
    folders = []
    raw_path = (configuration or {}).get("__raw_path__") if hasattr(configuration, "get") else None
    if isinstance(raw_path, str):
        folders.append(os.path.dirname(os.path.abspath(raw_path)))
    if "__file__" in globals():
        folders.append(os.path.dirname(os.path.abspath(globals()["__file__"])))
    return [*folders, KAGGLE_AGENT_DIR, os.getcwd()]


def read_deck(configuration=None) -> list[int]:
    """Return the 60 card IDs from deck.csv."""
    global _deck_cache
    if _deck_cache is None:
        for folder in deck_folders(configuration):
            path = os.path.join(folder, "deck.csv")
            if os.path.exists(path):
                with open(path) as f:
                    ids = [int(line) for line in f.read().split() if line.strip()]
                if len(ids) != 60:
                    raise ValueError(f"{path} has {len(ids)} cards, expected 60")
                _deck_cache = ids
                break
        else:
            raise FileNotFoundError("deck.csv not found")
    return list(_deck_cache)


def safe_default(select: dict) -> list[int]:
    """The simplest valid answer: the first minCount options (at least one if allowed)."""
    n = len(select["option"])
    k = max(select["minCount"], min(1, select["maxCount"]))
    return list(range(min(k, n)))


def is_valid(choice, select: dict) -> bool:
    n = len(select["option"])
    return (
        isinstance(choice, list)
        and all(isinstance(i, int) and 0 <= i < n for i in choice)
        and len(set(choice)) == len(choice)
        and select["minCount"] <= len(choice) <= select["maxCount"]
    )


def random_choice(select: dict) -> list[int]:
    n = len(select["option"])
    k = random.randint(select["minCount"], min(select["maxCount"], n))
    return random.sample(range(n), k)


# ---------------------------------------------------------------- policy and fallback
def policy():
    """v9's policy prior, or None (no weights or card table, or AGENT_OFF=policy_model)."""
    if policy_model is None or "policy_model" in OFF:
        return None
    return policy_model.get()


def policy_rank(obs: dict) -> list[int] | None:
    """The policy's option order at a single or multi-card pick (multi unless
    AGENT_OFF=policy_multi), most likely first; None without a policy or if it fails."""
    model = policy()
    if model is None:
        return None
    if not (policy_features.learnable(obs) or ("policy_multi" not in OFF and policy_features.multi_pick(obs))):
        return None
    try:
        order = model.ranking(obs)
    except Exception:  # noqa: BLE001 - a policy failure falls back to the generic move
        return None
    return order if sorted(order) == list(range(len(obs["select"]["option"]))) else None


def fallback(obs: dict) -> list[int]:
    """The tiny generic fallback: go first when asked, else search_core.generic_choice (evolve,
    play, attach, ability, attack, end; bench and search picks take all they may)."""
    sel = obs["select"]
    if sel.get("context") == X_GO_FIRST:
        want = T_YES if GO_FIRST else T_NO
        pick = [i for i, o in enumerate(sel["option"]) if o.get("type") == want]
        return pick[:1] or safe_default(sel)
    if search_core is None:
        return safe_default(sel)
    return search_core.generic_choice(obs)


def pick_count(obs: dict) -> tuple[int, str]:
    """How many cards a multi-card pick takes: the v10 count model's k (unless
    AGENT_OFF=policy_count), else as many as the generic fallback takes (all it may for bench
    and search picks, as few as it may for discards and costs)."""
    sel = obs["select"]
    model = policy()
    if model is not None and "policy_count" not in OFF:
        try:
            k = model.count(obs)
        except Exception:  # noqa: BLE001 - a count failure falls back to the fallback's count
            k = None
        if isinstance(k, int) and sel["minCount"] <= k <= min(sel["maxCount"], len(sel["option"])):
            return k, "count"
    return len(fallback(obs)), "fallback count"


def policy_choice(obs: dict) -> tuple[list[int], str]:
    """The policy's move: its top option at a single pick; at a multi-card pick its top k
    options (pick_count). Else the generic fallback."""
    ranked = policy_rank(obs)
    if ranked:
        if policy_features.learnable(obs):
            return [ranked[0]], "policy"
        k, how = pick_count(obs)
        if k or how == "count":
            return ranked[:k], f"policy multi ({how} {k})"
    return fallback(obs), "generic"


def choose(obs: dict) -> tuple[list[int], str]:
    """The default move (before any search). Returns (choice, reason)."""
    new_game(obs)
    return policy_choice(obs)


def ours_policy(obs: dict) -> list[int]:
    """Our side inside search rollouts: the policy's move (unless AGENT_OFF=policy_rollout),
    else the generic fallback."""
    return fallback(obs) if "policy_rollout" in OFF else policy_choice(obs)[0]


def new_game(obs: dict) -> None:
    """v7 `round_reset`: a new game of the match (a new `current.round`, or the turn counter
    going back) restarts the search clock."""
    if "round_reset" in OFF:
        return
    cur = obs.get("current") or {}
    rnd, turn = cur.get("round"), cur.get("turn")
    new_round = rnd is not None and _memory.get("round") is not None and rnd != _memory["round"]
    turn_back = _memory.get("turn") is not None and turn is not None and turn < _memory["turn"]
    _memory["round"], _memory["turn"] = rnd, turn
    if new_round or turn_back:
        _memory.update(PER_GAME, turn=turn)


# ---------------------------------------------------------------- search (v7 step 3)
# At high-leverage single picks, search_core.search() compares the default move with the
# policy's next options by 2-ply search over sampled worlds and keeps the default unless
# another is clearly better. Any failure plays the default.
SEARCH_CONTEXTS = {X_MAIN, X_SWITCH, X_TO_ACTIVE, X_TARGET, X_ATTACH_TARGET}
SEARCH_K = 6
# Per match (reset on the deck request): the most of each opponent card seen at once, so games
# 2-3 draw the opponent's hidden cards from decks matching everything seen in the match.
_MATCH = {"opp_seen": {}, "instance": f"{random.getrandbits(32):08x}", "decks": 0, "resets": 0}


def note_seen(obs: dict) -> None:
    cur = obs.get("current") or {}
    if search_core is None or not cur.get("players"):
        return
    me = cur["yourIndex"]
    seen = _MATCH["opp_seen"]
    for c, n in search_core.seen_counts(cur, 1 - me, me).items():
        seen[c] = max(seen.get(c, 0), n)


def searchable(obs: dict) -> bool:
    sel, cur = obs["select"], obs.get("current") or {}
    return (search_core is not None and search_core.api is not None and "search" not in OFF
            and bool(obs.get("search_begin_input")) and cur.get("turn", 0) >= 1
            and sel.get("context") in SEARCH_CONTEXTS and sel["maxCount"] == 1
            and sel["minCount"] <= 1 and len(sel["option"]) >= 2)


def search_candidates(obs: dict, first: int) -> list[int]:
    """The default move, then the policy's ranking (or the options in order); at most SEARCH_K."""
    order = policy_rank(obs) or list(range(len(obs["select"]["option"])))
    return ([first] + [i for i in order if i != first])[:SEARCH_K]


def maybe_search(obs: dict, configuration, choice: list[int], reason: str):
    """Search this decision if it is a high-leverage single pick; returns (choice, reason)."""
    global LAST_SEARCH
    if not searchable(obs):
        return choice, reason
    cur = obs["current"]
    clock = _memory.get("clock", 0.0)
    budget = search_core.decision_budget(clock, _memory.get("searches", 0))
    _memory["searches"] = _memory.get("searches", 0) + 1
    deck = read_deck(configuration)
    cands = search_candidates(obs, choice[0])
    seen = dict(_MATCH["opp_seen"])
    prior = search_core.load_prior()
    rng = search_core._rng
    idx, info = search_core.search(
        obs, deck, cands, choice[0], lambda: ours_policy, budget,
        lambda: search_core.opponent_deck(seen, deck, prior, rng))
    if info.get("means"):
        LAST_SEARCH = {"cands": list(cands), "means": info["means"], "base": choice[0], "chosen": idx,
                       "worlds": info.get("worlds", 0), "policy": policy() is not None}
    search_core.log_search({"ctx": {"instance": _MATCH["instance"], "decks": _MATCH["decks"],
                                    "resets": _MATCH["resets"]},
                            "turn": cur.get("turn"), "round": cur.get("round"),
                            "context": obs["select"].get("context"), "options": len(obs["select"]["option"]),
                            "clock_s": round(clock, 3), "changed": idx != choice[0],
                            "opts": {str(i): obs["select"]["option"][i] for i in cands}, **info})
    if idx == choice[0]:
        return choice, reason
    return [idx], f"search: option {idx} over {reason}'s {choice[0]}"


def agent(obs: dict, configuration=None) -> list[int]:
    global LAST_REASON, LAST_SEARCH
    LAST_SEARCH = None
    if obs.get("select") is None:
        _MATCH.update(opp_seen={}, decks=_MATCH["decks"] + 1, resets=0)
        _memory.update(PER_GAME, round=None)
        LAST_REASON = "deck"
        return read_deck(configuration)

    t0 = time.perf_counter()
    select = obs["select"]
    try:
        clock_before = _memory.get("clock", 0.0)
        choice, reason = choose(obs)
        if clock_before > 0 and _memory.get("clock") == 0.0:
            _MATCH["resets"] += 1  # round_reset started a new game (it zeroes the clock)
        if not is_valid(choice, select):
            reason, choice = f"generic (policy gave {choice!r})", fallback(obs)
        if is_valid(choice, select):
            LAST_REASON = reason
            try:
                note_seen(obs)
                found, why = maybe_search(obs, configuration, choice, reason)
                if is_valid(found, select):
                    choice, LAST_REASON = found, why
            except Exception as e:  # noqa: BLE001 - search must never cost a match
                LAST_REASON = f"{reason} (search failed: {type(e).__name__})"
            return choice
        LAST_REASON = f"fallback: invalid choice {choice!r} from '{reason}'"
    except Exception as e:  # noqa: BLE001 - never lose a match to a bug
        LAST_REASON = f"fallback: {type(e).__name__}: {e}"
    finally:
        _memory["clock"] = _memory.get("clock", 0.0) + time.perf_counter() - t0
    return safe_default(select)
