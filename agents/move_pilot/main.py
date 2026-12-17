"""Move-model pilot: plays any field deck the way that deck's top players do (v11 step 0 / 3a, evals only).

docs/strategy/v11.md sections 5 and 12. Step 0's simulated leaderboard (scripts/field_check.sh, PILOT=this
folder) copies this folder once per field deck and sets deck.csv (and opp_deck.csv, the opponent's list)
per pair. Step 3a's run (tools/opponent_model.py) writes the models; copy its `move_models/` folder
(index.json + arch-<attacker>.npz + generic.npz) into this folder, and agent/card_table.json next to it.

How it plays:
- The model: the deck's main attacker (most prizes, then copies, then stage; tools/meta_report.py's
  grouping) picks `move_models/arch-<attacker>.npz` through index.json; a held-out or unknown deck plays
  `generic.npz`. A model trained on another deck's attacker is never used for this one.
- A single pick: the model's top option. A multi-card pick: the model's pick count (its count model; else
  as many as search_core.generic_choice takes), then its top options. Anything the model doesn't cover
  (go first: yes; setup with one option...) and any failure: search_core.generic_choice, then the first
  legal options. It never returns an illegal move.
- MOVE_PILOT_SEARCH=1 (off by default): at high-leverage single picks, search_core.search compares the
  model's move with its next options over sampled worlds (the opponent's hidden cards from opp_deck.csv),
  the model playing our side of each rollout, as agent/main.py does; SEARCH_BUDGET_SCALE scales it.

LAST_REASON names the model file used ("model arch-756", "model generic", "generic fallback").
Kaggle loading rules apply (exec in an empty namespace, the agent is the last callable, imports at the
top). The helper modules are copies of agent/'s (tests/test_move_pilot.py checks they match: the models
are trained on agent/policy_features.py's features).
"""

import json
import os
import time

try:  # helpers next to this file (copies of agent/'s); numpy may be absent on CI
    import policy_features
    import policy_model
    import value_features
except ImportError:
    policy_features = policy_model = value_features = None
try:
    import search_core
except ImportError:
    search_core = None

KAGGLE_AGENT_DIR = "/kaggle_simulations/agent"
SEARCH_ON = os.environ.get("MOVE_PILOT_SEARCH", "0") == "1"
T_YES = 1
X_MAIN, X_SWITCH, X_TO_ACTIVE, X_TARGET, X_ATTACH_TARGET, X_GO_FIRST = 0, 3, 4, 15, 21, 41
SEARCH_CONTEXTS = {X_MAIN, X_SWITCH, X_TO_ACTIVE, X_TARGET, X_ATTACH_TARGET}
SEARCH_K = 6

LAST_REASON = ""
_state: dict = {"folder": None, "decks": {}, "model": None, "model_name": None, "loaded": False,
                "clock": 0.0, "searches": 0, "round": None, "turn": None}


def deck_folders(configuration) -> list[str]:
    folders = []
    raw_path = (configuration or {}).get("__raw_path__") if hasattr(configuration, "get") else None
    if isinstance(raw_path, str):
        folders.append(os.path.dirname(os.path.abspath(raw_path)))
    if "__file__" in globals():
        folders.append(os.path.dirname(os.path.abspath(globals()["__file__"])))
    return [*folders, KAGGLE_AGENT_DIR, os.getcwd()]


def folder(configuration=None) -> str:
    """The folder holding deck.csv (this pilot's folder)."""
    if _state["folder"] is None:
        for f in deck_folders(configuration):
            if os.path.exists(os.path.join(f, "deck.csv")):
                _state["folder"] = f
                break
        else:
            raise FileNotFoundError("deck.csv not found")
    return _state["folder"]


def read_ids(name: str, configuration=None) -> list[int] | None:
    """Card ids from `name` (deck.csv, opp_deck.csv) in this folder; None if missing."""
    if name not in _state["decks"]:
        path = os.path.join(folder(configuration), name)
        ids = None
        if os.path.exists(path):
            with open(path) as f:
                ids = [int(x) for x in f.read().split() if x.strip()]
            if len(ids) != 60:
                raise ValueError(f"{path} has {len(ids)} cards, expected 60")
        _state["decks"][name] = ids
    return _state["decks"][name]


def main_attacker(deck: list[int]) -> int | None:
    """The deck's Pokémon with the most prizes, then copies, then stage (tools/meta_report.py)."""
    tab = value_features.table() if value_features else {}
    counts: dict = {}
    for c in deck:
        counts[c] = counts.get(c, 0) + 1
    mons = [(row[value_features.K_PRIZES], n, row[value_features.K_STAGE], -cid, cid) for cid, n in counts.items()
            if (row := tab.get(cid)) and row[value_features.K_KIND] == 0]
    return max(mons)[-1] if mons else None


def model_file(deck: list[int], index: dict) -> str | None:
    """The weights file for this deck: its attacker's own model, else the generic one."""
    entry = (index.get("decks") or {}).get(str(main_attacker(deck)))
    return (entry or {}).get("weights") or index.get("generic")


def model(configuration=None):
    """This deck's move model (loaded once), or None (no models, no card table, no numpy)."""
    if not _state["loaded"]:
        _state["loaded"] = True
        try:
            if policy_model is not None and value_features.has_table():
                base = os.path.join(folder(configuration), "move_models")
                with open(os.path.join(base, "index.json")) as f:
                    index = json.load(f)
                name = model_file(read_ids("deck.csv", configuration), index)
                if name:
                    _state["model"] = policy_model.PolicyModel.load(os.path.join(base, name))
                    _state["model_name"] = name.rsplit(".", 1)[0]
        except (OSError, ValueError, KeyError):
            _state["model"] = None
    return _state["model"]


def safe_default(select: dict) -> list[int]:
    n = len(select["option"])
    k = max(select["minCount"], min(1, select["maxCount"]))
    return list(range(min(k, n)))


def is_valid(choice, select: dict) -> bool:
    n = len(select["option"])
    return (isinstance(choice, list) and all(isinstance(i, int) and 0 <= i < n for i in choice)
            and len(set(choice)) == len(choice) and select["minCount"] <= len(choice) <= select["maxCount"])


def fallback(obs: dict) -> list[int]:
    sel = obs["select"]
    if sel.get("context") == X_GO_FIRST:
        pick = [i for i, o in enumerate(sel["option"]) if o.get("type") == T_YES]
        return pick[:1] or safe_default(sel)
    if search_core is None:
        return safe_default(sel)
    return search_core.generic_choice(obs)


def model_choice(obs: dict) -> tuple[list[int], str]:
    """The model's move: top option at a single pick; count model then top k at a multi-card pick."""
    m = _state["model"]
    sel = obs["select"]
    if m is not None and policy_features.covered(obs):
        try:
            order = m.ranking(obs)
            if sorted(order) == list(range(len(sel["option"]))):
                if policy_features.learnable(obs):
                    return [order[0]], f"model {_state['model_name']}"
                k = m.count(obs)
                how = "count"
                if not (isinstance(k, int) and sel["minCount"] <= k <= min(sel["maxCount"], len(sel["option"]))):
                    k, how = len(fallback(obs)), "fallback count"
                return order[:k], f"model {_state['model_name']} multi ({how} {k})"
        except Exception as e:  # noqa: BLE001 - a model failure plays the fallback
            return fallback(obs), f"generic fallback (model failed: {type(e).__name__})"
    return fallback(obs), "generic fallback"


def rollout_policy(obs: dict) -> list[int]:
    return model_choice(obs)[0]


def new_game(obs: dict) -> None:
    cur = obs.get("current") or {}
    rnd, turn = cur.get("round"), cur.get("turn")
    if ((rnd is not None and _state["round"] is not None and rnd != _state["round"])
            or (_state["turn"] is not None and turn is not None and turn < _state["turn"])):
        _state.update(clock=0.0, searches=0)
    _state["round"], _state["turn"] = rnd, turn


def maybe_search(obs: dict, configuration, choice: list[int], reason: str) -> tuple[list[int], str]:
    sel, cur = obs["select"], obs.get("current") or {}
    if not (SEARCH_ON and search_core is not None and search_core.api is not None and obs.get("search_begin_input")
            and cur.get("turn", 0) >= 1 and sel.get("context") in SEARCH_CONTEXTS and sel["maxCount"] == 1
            and sel["minCount"] <= 1 and len(sel["option"]) >= 2):
        return choice, reason
    deck = read_ids("deck.csv", configuration)
    theirs = read_ids("opp_deck.csv", configuration) or deck
    order = None
    if _state["model"] is not None:
        try:
            order = _state["model"].ranking(obs)
        except Exception:  # noqa: BLE001
            order = None
    cands = ([choice[0]] + [i for i in (order or range(len(sel["option"]))) if i != choice[0]])[:SEARCH_K]
    budget = search_core.decision_budget(_state["clock"], _state["searches"])
    _state["searches"] += 1
    idx, _ = search_core.search(obs, deck, cands, choice[0], lambda: rollout_policy, budget, lambda: list(theirs))
    if idx == choice[0]:
        return choice, reason
    return [idx], f"search: option {idx} over {reason}'s {choice[0]}"


def agent(obs: dict, configuration=None) -> list[int]:
    global LAST_REASON
    if obs.get("select") is None:
        _state.update(clock=0.0, searches=0, round=None, turn=None)
        LAST_REASON = "deck"
        return read_ids("deck.csv", configuration)
    select = obs["select"]
    t0 = time.perf_counter()
    try:
        new_game(obs)
        model(configuration)
        choice, reason = model_choice(obs)
        if not is_valid(choice, select):
            choice, reason = fallback(obs), f"generic fallback (model gave {choice!r})"
        if is_valid(choice, select):
            try:
                found, why = maybe_search(obs, configuration, choice, reason)
                if is_valid(found, select):
                    choice, reason = found, why
            except Exception as e:  # noqa: BLE001 - search never costs a match
                reason = f"{reason} (search failed: {type(e).__name__})"
            LAST_REASON = reason
            return choice
        LAST_REASON = f"fallback: invalid choice {choice!r} from '{reason}'"
    except Exception as e:  # noqa: BLE001 - never lose a match to a bug
        LAST_REASON = f"fallback: {type(e).__name__}: {e}"
    finally:
        _state["clock"] += time.perf_counter() - t0
    return safe_default(select)
