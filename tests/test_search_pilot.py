"""The search pilot loads like a Kaggle agent and stays valid without the engine (CI)."""

import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from run_matches import load_like_kaggle

PATH = str(ROOT / "agents" / "search_pilot" / "main.py")


def test_loads_and_agent_is_last_callable():
    env = load_like_kaggle(PATH)
    assert env["__agent__"].__name__ == "agent"


def test_without_engine_takes_first_option(tmp_path):
    env = load_like_kaggle(PATH)
    env["api"] = None
    sel = {"option": [{}, {}, {}], "minCount": 1, "maxCount": 1}
    obs = {"select": sel, "current": {"turn": 3}, "search_begin_input": "x", "logs": []}
    assert env["agent"](obs, {}) == [0]


def test_guesses_fill_every_hidden_zone():
    env = load_like_kaggle(PATH)
    mine, theirs = [1] * 30 + [2] * 30, [3] * 50 + [4] * 10
    mon = {"id": 2, "energyCards": [{"id": 1}], "tools": [], "preEvolution": []}
    cur = {"yourIndex": 0, "stadium": [], "players": [
        {"prize": [None] * 6, "deckCount": 45, "handCount": 7, "hand": [{"id": 1}] * 7,
         "active": [mon], "bench": [], "discard": []},
        {"prize": [None] * 5, "deckCount": 40, "handCount": 8, "hand": None,
         "active": [{"id": 4, "energyCards": [], "tools": [], "preEvolution": []}], "bench": [],
         "discard": [{"id": 3}]},
    ]}
    yd, yp, od, op, oh = env["guesses"]({"current": cur}, mine, theirs, random.Random(0))
    assert (len(yd), len(yp), len(od), len(op), len(oh)) == (45, 6, 40, 5, 8)
