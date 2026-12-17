"""PTCG agent entry point (Kaggle `cabt` environment). v11: Mega Lopunny ex, read the opponent, search on the chain.

v11 (docs/strategy/v11.md, section 14; owner 2026-12-17): the deck is the Mega Lopunny ex list
(docs/deck.md). One decision, in order (every step wrapped; a failure falls to the next):
1. Read the opponent: a deck belief over the field's known lists (deck_belief.py + deck_belief.json,
   step 3a), updated from every card they show, kept for the whole match.
2. Default move: our policy (policy_weights.npz, step 3a's agent-half model for our deck: single
   picks and multi-card picks with its count model), else search_core.generic_choice.
3. Whole-turn search (turn_search.py, step 4) when shipped: decide(obs, ctx, budget) may replace it.
4. Else, at high-leverage single picks, v9's 2-ply search, now with the opponent's side of every
   rollout played by their deck's move model (move_policy.py + move_models/, step 3a) for the deck
   drawn from the belief, and leaves scored by the chain (chain.py, step 3b) when shipped, else by
   the v8 value model.
5. LAST_PREDICTION: the chain's prediction for this turn (damage, ko, prizes, reply_prizes, win),
   logged by tools/run_matches.py and scored by tools/turn_metrics.py.
AGENT_OFF tokens (A/Bs only; Kaggle never sets them): turn_search, chain, move_model, belief, plus
v9's policy_model, policy_multi, policy_count, policy_rollout, search, round_reset.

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

import json
import os
import random
import time
from types import SimpleNamespace

try:  # v7 search core, next to this file (agent/search_core.py)
    import search_core
except ImportError:
    search_core = None
try:  # v9 policy prior (numpy), next to this file; absent on CI without numpy
    import policy_features
    import policy_model
except ImportError:
    policy_features = policy_model = None
try:  # v11 step 3a: the opponent's move models (numpy) and deck belief (pure Python)
    import move_policy
except ImportError:
    move_policy = None
try:
    import deck_belief
except ImportError:
    deck_belief = None
try:  # v11 step 3b: the turn -> attack -> prizes -> race chain (optional until it ships)
    import chain
except ImportError:
    chain = None
try:  # v11 step 4: whole-turn search (optional until it ships)
    import turn_search
except ImportError:
    turn_search = None

KAGGLE_AGENT_DIR = "/kaggle_simulations/agent"

# Why the last move was chosen. The local match runner writes it into replays.
LAST_REASON = ""
# The search run for the last move (candidates, mean leaf scores, the default move), or None.
# tools/run_matches.py keeps it in the replay as the teacher for tools/train_deck_policy.py.
LAST_SEARCH = None
# v11: the chain's prediction for this turn ({damage, ko, prizes, reply_prizes, win}), or None.
LAST_PREDICTION = None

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


# ---------------------------------------------------------------- reading the opponent (v11 4.3)
HERE = os.path.dirname(os.path.abspath(globals().get("__file__", "main.py")))
BELIEF_TOP = 20  # worlds draw the opponent's list from the belief's most likely lists
# Per match (reset on the deck request): the most of each opponent card seen at once (v7), and the
# deck belief, whose finished games carry into games 2-3 (the deck is the same all match).
_MATCH = {"opp_seen": {}, "instance": f"{random.getrandbits(32):08x}", "decks": 0, "resets": 0,
          "belief": None, "first": None, "ranked": None}
_SHARED = {"folder": None, "mp": None, "mp_loaded": False, "belief_data": None, "belief_loaded": False}


def agent_folder(configuration=None) -> str:
    """This agent's folder (deck.csv, models): found once, from deck_folders."""
    if _SHARED["folder"] is None:
        for f in deck_folders(configuration):
            if os.path.exists(os.path.join(f, "deck.csv")):
                _SHARED["folder"] = f
                break
        else:
            _SHARED["folder"] = HERE
    return _SHARED["folder"]


def move_models():
    """Step 3a's MovePolicy over agent/move_models/, or None (missing, or AGENT_OFF=move_model)."""
    if move_policy is None or "move_model" in OFF:
        return None
    if not _SHARED["mp_loaded"]:
        _SHARED["mp_loaded"] = True
        folder = os.path.join(agent_folder(), "move_models")
        if os.path.exists(os.path.join(folder, "index.json")):
            try:
                _SHARED["mp"] = move_policy.MovePolicy(folder)
            except Exception:  # noqa: BLE001 - no models: the opponent plays generic in rollouts
                _SHARED["mp"] = None
    return _SHARED["mp"]


def belief_data():
    """(catalogue, Rates) from agent/deck_belief.json, or None."""
    if deck_belief is None or "belief" in OFF:
        return None
    if not _SHARED["belief_loaded"]:
        _SHARED["belief_loaded"] = True
        try:
            with open(os.path.join(agent_folder(), "deck_belief.json")) as f:
                d = json.load(f)
            cat = [c for c in d["catalogue"] if len(c.get("ids") or []) == 60]
            if cat:
                _SHARED["belief_data"] = (cat, deck_belief.Rates.from_json(d.get("rates") or {}))
        except (OSError, ValueError, KeyError, TypeError):
            _SHARED["belief_data"] = None
    return _SHARED["belief_data"]


def belief():
    """This match's DeckBelief (made on first use), or None."""
    if _MATCH["belief"] is None:
        data = belief_data()
        if data is not None:
            _MATCH["belief"] = deck_belief.DeckBelief(*data)
    return _MATCH["belief"]


def own_turns(turn: int, first: int, p: int) -> int:
    """Turns player p has begun by global turn `turn` (tools/opponent_model.py's count)."""
    turn = max(0, turn or 0)
    return (turn + 1) // 2 if p == first else turn // 2


def note_seen(obs: dict) -> None:
    """Record the opponent's shown cards: v7's running maximum and the deck belief's evidence."""
    cur = obs.get("current") or {}
    if search_core is None or not cur.get("players"):
        return
    me = cur["yourIndex"]
    shown = search_core.seen_counts(cur, 1 - me, me)
    seen = _MATCH["opp_seen"]
    for c, n in shown.items():
        seen[c] = max(seen.get(c, 0), n)
    turn = cur.get("turn") or 0
    sel = obs.get("select") or {}
    if _MATCH["first"] is None and turn >= 1 and sel.get("context") == X_MAIN:
        _MATCH["first"] = me if turn % 2 == 1 else 1 - me  # our main step: our turn
    b = belief()
    if b is not None:
        first = _MATCH["first"] if _MATCH["first"] is not None else me
        b.observe(shown, own_turns(turn, first, 1 - me))
        _MATCH["ranked"] = None


def ranked_lists() -> list:
    """The belief's top lists [(index, probability)], computed once per decision."""
    b = belief()
    if b is None:
        return []
    if _MATCH["ranked"] is None:
        _MATCH["ranked"] = b.ranked(BELIEF_TOP)
    return _MATCH["ranked"]


def sample_opp_deck(rng, my_deck: list[int]) -> list[int]:
    """One world's opponent list: drawn from the belief's top lists by posterior, else v7's guess."""
    b = belief()
    if b is not None:
        try:
            top = ranked_lists()
            if top:
                i = rng.choices([j for j, _ in top], weights=[max(p, 1e-12) for _, p in top])[0]
                return list(b.meta[i]["ids"])
        except Exception:  # noqa: BLE001, S110 - fall back to v7's guess
            pass
    return search_core.opponent_deck(dict(_MATCH["opp_seen"]), my_deck, search_core.load_prior(), rng)


def opp_hand_probs(obs: dict) -> dict:
    """P(card in their hand) mixed over the belief's top lists (uniform over what is unseen)."""
    b = belief()
    cur = obs.get("current") or {}
    if b is None or not cur.get("players"):
        return {}
    me = cur["yourIndex"]
    shown = search_core.seen_counts(cur, 1 - me, me)
    hand = cur["players"][1 - me].get("handCount") or 0
    return deck_belief.hand_probs([(b.lists[i], p) for i, p in ranked_lists()], shown, hand)


def theirs_policy(deck):
    """Rollout policy for the opponent's side: their deck's move model, else generic (one per deck,
    cached for the match's life of the module)."""
    mp = move_models()
    if mp is None:
        return search_core.generic_choice
    key = tuple(sorted(deck))
    cache = _SHARED.setdefault("theirs", {})
    if key not in cache:
        cache[key] = mp.policy_for(deck)
    return cache[key]


def ours_probs(obs: dict):
    """Our policy's distribution over obs['select']['option'] (any decision), or None."""
    model = policy()
    if model is None or policy_features is None:
        return None
    try:
        if not (policy_features.learnable(obs) or policy_features.multi_pick(obs)):
            return None
        return [float(x) for x in model.probs(obs)]
    except Exception:  # noqa: BLE001 - no distribution: the caller plays greedy
        return None


# ---------------------------------------------------------------- the chain (v11 4.1, step 3b)
def chain_on() -> bool:
    return chain is not None and "chain" not in OFF and hasattr(chain, "predict")


def leaf_dict(obs: dict, me: int, root: dict | None = None) -> dict:
    """The chain's prediction at a position (step 3b); without it, the value model's win chance."""
    if chain_on():
        try:
            d = chain.predict(obs, me, root)
            if isinstance(d, dict) and isinstance(d.get("win"), (int, float)):
                return d
        except Exception:  # noqa: BLE001, S110 - fall back to the value model
            pass
    get = getattr(search_core, "leaf_model", None)
    model = get() if get is not None else None
    if model is not None:
        try:
            return {"win": float(model.value(obs, me))}
        except Exception:  # noqa: BLE001, S110
            pass
    return {}


def leaf_fn_for(root: dict):
    """search_core's leaf hook for a search from `root` (the real decision's observation): the chain's
    win chance on evaluate()'s scale; None = the value model."""
    def leaf_fn(obs: dict, me: int):
        if not chain_on():
            return None
        w = leaf_dict(obs, me, root).get("win")
        return None if w is None else (float(w) - 0.5) * 2 * search_core.VALUE_SCALE
    return leaf_fn


def predict_turn(obs: dict) -> dict | None:
    """LAST_PREDICTION for the real position (root=None: the chain's forward prediction for this turn)."""
    cur = obs.get("current") or {}
    if not cur.get("players"):
        return None
    d = leaf_dict(obs, cur["yourIndex"], None)
    out = {k: float(d[k]) for k in ("damage", "ko", "prizes", "reply_prizes", "win")
           if isinstance(d.get(k), (int, float))}
    return out or None


# ---------------------------------------------------------------- time (600 s per agent per game)
# v11: the move models make rollouts dearer than v9's, and turn_search plans whole turns, so the
# game's search time rises from v7's 75 s. Kaggle gives 600 s per agent per game, on 2 vCPUs.
TARGET_S = 240.0  # spread the game's searches over this much charged time
HARD_STOP_S = 420.0  # from here on, no search: the policy plays instantly
MAX_S, MIN_S = 6.0, 0.1
EST_SEARCHES, MIN_LEFT = 60, 12
BUDGET_SCALE = float(os.environ.get("SEARCH_BUDGET_SCALE", "1") or 1)


def decision_budget(used: float, done: int) -> float:
    """Seconds for this decision's search: what's left of TARGET_S over the searches expected to
    remain, capped at MAX_S; 0 once HARD_STOP_S is used."""
    if used >= HARD_STOP_S:
        return 0.0
    left = max(MIN_LEFT, EST_SEARCHES - done)
    return BUDGET_SCALE * max(MIN_S, min(MAX_S, (TARGET_S - used) / left))


# ---------------------------------------------------------------- search
# At high-leverage single picks, search_core.search() compares the default move with the
# policy's next options by 2-ply search over sampled worlds and keeps the default unless
# another is clearly better. Any failure plays the default.
SEARCH_CONTEXTS = {X_MAIN, X_SWITCH, X_TO_ACTIVE, X_TARGET, X_ATTACH_TARGET}
SEARCH_K = 6


def searchable(obs: dict) -> bool:
    sel, cur = obs["select"], obs.get("current") or {}
    return (search_core is not None and search_core.api is not None and "search" not in OFF
            and bool(obs.get("search_begin_input")) and cur.get("turn", 0) >= 1
            and sel.get("context") in SEARCH_CONTEXTS and sel["maxCount"] == 1
            and sel["minCount"] <= 1 and len(sel["option"]) >= 2)


def turn_searchable(obs: dict) -> bool:
    """Decisions offered to step 4's whole-turn search: any with 2+ options and a search input."""
    sel, cur = obs["select"], obs.get("current") or {}
    return (turn_search is not None and hasattr(turn_search, "decide") and "turn_search" not in OFF
            and search_core is not None and search_core.api is not None and "search" not in OFF
            and bool(obs.get("search_begin_input")) and cur.get("turn", 0) >= 1
            and len(sel["option"]) >= 2 and sel["maxCount"] >= 1)


def search_candidates(obs: dict, first: int) -> list[int]:
    """The default move, then the policy's ranking (or the options in order); at most SEARCH_K."""
    order = policy_rank(obs) or list(range(len(obs["select"]["option"])))
    return ([first] + [i for i in order if i != first])[:SEARCH_K]


def make_ctx(obs: dict, configuration, choice: list[int], budget: float):
    """What turn_search.decide gets (the interface agreed with steps 3b and 4)."""
    deck = read_deck(configuration)
    rng = search_core._rng
    return SimpleNamespace(
        me=obs["current"]["yourIndex"], my_deck=deck, default=list(choice), ranking=policy_rank(obs),
        ours=ours_policy, ours_probs=ours_probs, theirs_for=theirs_policy,
        sample_opp_deck=lambda r=None: sample_opp_deck(r or rng, deck), opp_hand_probs=lambda: opp_hand_probs(obs),
        leaf=lambda o, me, root=obs: leaf_dict(o, me, root), root=obs, rng=rng,
        deadline=time.perf_counter() + budget, budget_s=budget)


def run_turn_search(obs: dict, configuration, choice: list[int], budget: float):
    """Step 4's whole-turn search: (choice or None, info)."""
    ctx = make_ctx(obs, configuration, choice, budget)
    found, info = turn_search.decide(obs, ctx, budget)
    info = info if isinstance(info, dict) else {}
    if found is not None and not is_valid(found, obs["select"]):
        info["invalid"] = repr(found)[:80]
        found = None
    return found, info


def maybe_search(obs: dict, configuration, choice: list[int], reason: str):
    """Search this decision if it is worth it; returns (choice, reason)."""
    global LAST_SEARCH, LAST_PREDICTION
    ts, two_ply = turn_searchable(obs), searchable(obs)
    if not (ts or two_ply):
        return choice, reason
    cur = obs["current"]
    clock = _memory.get("clock", 0.0)
    budget = decision_budget(clock, _memory.get("searches", 0))
    if budget <= 0:
        return choice, reason
    _memory["searches"] = _memory.get("searches", 0) + 1
    if ts:
        t0 = time.perf_counter()
        try:
            found, info = run_turn_search(obs, configuration, choice, budget)
        except Exception as e:  # noqa: BLE001 - the whole-turn search must never cost a move
            found, info = None, {"errors": {f"{type(e).__name__}: {str(e)[:60]}": 1}}
        if isinstance(info.get("prediction"), dict):
            pred = {k: float(v) for k, v in info["prediction"].items()
                    if k in ("damage", "ko", "prizes", "reply_prizes", "win") and isinstance(v, (int, float))}
            LAST_PREDICTION = pred or LAST_PREDICTION
        search_core.log_search({"ctx": {"instance": _MATCH["instance"], "decks": _MATCH["decks"]},
                                "kind": "turn_search", "turn": cur.get("turn"), "round": cur.get("round"),
                                "context": obs["select"].get("context"), "options": len(obs["select"]["option"]),
                                "multi": obs["select"]["maxCount"] > 1, "budget": round(budget, 3),
                                "move_model": move_models() is not None, "chain": chain_on(),
                                "belief": belief() is not None,
                                "clock_s": round(clock, 3), "changed": found is not None and found != choice,
                                **{k: v for k, v in info.items() if k != "prediction"}})
        if found is not None:
            if info.get("means"):
                LAST_SEARCH = {"cands": info.get("cands"), "means": info["means"], "base": choice[0],
                               "chosen": found[0] if len(found) == 1 else found,
                               "worlds": info.get("worlds", 0), "policy": policy() is not None, "kind": "turn"}
            if found == choice:
                return choice, f"{reason} (turn search agrees)"
            return found, f"turn search: {found} over {reason}'s {choice}"
        budget = max(0.0, budget - (time.perf_counter() - t0))
        if not two_ply or budget <= MIN_S:
            return choice, reason
    deck = read_deck(configuration)
    cands = search_candidates(obs, choice[0])
    rng = search_core._rng
    idx, info = search_core.search(
        obs, deck, cands, choice[0], lambda: ours_policy, budget, lambda: sample_opp_deck(rng, deck),
        theirs_policy=theirs_policy if move_models() is not None else None,
        leaf_fn=leaf_fn_for(obs) if chain_on() else None)
    if info.get("means"):
        LAST_SEARCH = {"cands": list(cands), "means": info["means"], "base": choice[0], "chosen": idx,
                       "worlds": info.get("worlds", 0), "policy": policy() is not None}
    search_core.log_search({"ctx": {"instance": _MATCH["instance"], "decks": _MATCH["decks"],
                                    "resets": _MATCH["resets"]},
                            "turn": cur.get("turn"), "round": cur.get("round"),
                            "context": obs["select"].get("context"), "options": len(obs["select"]["option"]),
                            "clock_s": round(clock, 3), "changed": idx != choice[0],
                            "move_model": move_models() is not None, "belief": belief() is not None,
                            "opts": {str(i): obs["select"]["option"][i] for i in cands}, **info})
    if idx == choice[0]:
        return choice, reason
    return [idx], f"search: option {idx} over {reason}'s {choice[0]}"


def start_game() -> None:
    """A new game of the match: the belief keeps the finished game as evidence; turn_search resets."""
    b = _MATCH["belief"]
    if b is not None:
        b.end_game()
    _MATCH["first"] = None
    if turn_search is not None and hasattr(turn_search, "new_game"):
        try:
            turn_search.new_game()
        except Exception:  # noqa: BLE001, S110
            pass


def agent(obs: dict, configuration=None) -> list[int]:
    global LAST_REASON, LAST_SEARCH, LAST_PREDICTION
    LAST_SEARCH = None
    LAST_PREDICTION = None
    if obs.get("select") is None:
        _MATCH.update(opp_seen={}, decks=_MATCH["decks"] + 1, resets=0, belief=None, first=None, ranked=None)
        _memory.update(PER_GAME, round=None)
        if turn_search is not None and hasattr(turn_search, "new_game"):
            try:
                turn_search.new_game()
            except Exception:  # noqa: BLE001, S110
                pass
        LAST_REASON = "deck"
        return read_deck(configuration)

    t0 = time.perf_counter()
    select = obs["select"]
    try:
        agent_folder(configuration)
        clock_before = _memory.get("clock", 0.0)
        choice, reason = choose(obs)
        if clock_before > 0 and _memory.get("clock") == 0.0:
            _MATCH["resets"] += 1  # round_reset started a new game (it zeroes the clock)
            start_game()
        if not is_valid(choice, select):
            reason, choice = f"generic (policy gave {choice!r})", fallback(obs)
        if is_valid(choice, select):
            LAST_REASON = reason
            try:
                note_seen(obs)
                if (obs.get("current") or {}).get("yourIndex") is not None and select.get("context") == X_MAIN:
                    LAST_PREDICTION = predict_turn(obs)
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
