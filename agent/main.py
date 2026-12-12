"""PTCG agent entry point (Kaggle `cabt` environment).

Kaggle calls `agent(obs)` once per decision:
- First call of each game: `obs["select"]` is None and the agent returns its 60-card deck.
- After that: return a list of option indices for `obs["select"]["option"]`, of length
  between `minCount` and `maxCount`, with no duplicates.

Any invalid answer or exception loses the whole best-of-3 match, so `agent()` always
falls back to a valid answer.

Baseline v0: random legal choices. Strategy comes after error analysis (see CLAUDE.md).
This file reads the observation as a plain dict and doesn't import the engine's `cg`
package, so it loads on CI without `data/`.
"""

import os
import random

HERE = os.path.dirname(os.path.abspath(__file__))
KAGGLE_AGENT_DIR = "/kaggle_simulations/agent"

# Why the last move was chosen. The local match runner writes it into replays.
LAST_REASON = ""

_deck_cache = None


def read_deck() -> list[int]:
    """Return the 60 card IDs from deck.csv next to this file (or Kaggle's agent dir)."""
    global _deck_cache
    if _deck_cache is None:
        for folder in (HERE, KAGGLE_AGENT_DIR, os.getcwd()):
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


def choose(obs: dict) -> tuple[list[int], str]:
    """Pick options for the current selection. Returns (choice, reason)."""
    select = obs["select"]
    n = len(select["option"])
    k = random.randint(select["minCount"], min(select["maxCount"], n))
    return random.sample(range(n), k), "random"


def agent(obs: dict) -> list[int]:
    global LAST_REASON
    if obs.get("select") is None:
        LAST_REASON = "deck"
        return read_deck()

    select = obs["select"]
    try:
        choice, reason = choose(obs)
        if is_valid(choice, select):
            LAST_REASON = reason
            return choice
        LAST_REASON = f"fallback: invalid choice {choice!r} from '{reason}'"
    except Exception as e:  # noqa: BLE001 - never lose a match to a bug
        LAST_REASON = f"fallback: {type(e).__name__}: {e}"
    return safe_default(select)
