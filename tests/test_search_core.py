"""v7 search core (agent/search_core.py): hidden-card guesses and probe safety. Runs on CI."""

import importlib.util
import random
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load_core():
    spec = importlib.util.spec_from_file_location("search_core_test", ROOT / "agent" / "search_core.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def board(deck_count=40, hand_count=6, op_hidden_prizes=6):
    me = {"active": [{"id": 1, "energyCards": [{"id": 8}], "tools": [], "preEvolution": []}],
          "bench": [], "discard": [{"id": 2}], "prize": [None] * 6, "hand": [{"id": 3}] * 7,
          "deckCount": deck_count, "handCount": 7}
    op = {"active": [{"id": 900, "energyCards": [], "tools": [], "preEvolution": []}],
          "bench": [], "discard": [], "prize": [None] * op_hidden_prizes, "hand": [],
          "deckCount": 47, "handCount": hand_count}
    return {"current": {"yourIndex": 0, "turn": 3, "players": [me, op], "stadium": []}}


def test_guesses_fill_every_hidden_zone():
    core = load_core()
    deck = [1] * 4 + [2] * 4 + [3] * 12 + [8] * 40
    obs = board()
    your_deck, your_prize, opp_deck, opp_prize, opp_hand = core.guesses(obs, deck, [900] + deck, random.Random(1))
    assert len(your_prize) == 6 and len(your_deck) == 40
    assert len(opp_hand) == 6 and len(opp_prize) == 6 and len(opp_deck) == 47
    # cards we can see are not guessed again: one Basic (1) is in play, so at most 3 hide
    assert (your_deck + your_prize).count(1) <= 3


def test_probe_never_runs_without_engine_or_on_trivial_picks():
    core = load_core()
    core.api = None
    obs = board()
    obs["select"] = {"option": [{}, {}], "minCount": 1, "maxCount": 1}
    obs["search_begin_input"] = "x"
    assert core.probe(obs, [1] * 60, {}) is None


def test_agent_survives_a_broken_probe(monkeypatch):
    spec = importlib.util.spec_from_file_location("agent_main_probe", ROOT / "agent" / "main.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    class Broken:
        @staticmethod
        def probe(*_a, **_k):
            raise RuntimeError("boom")

    monkeypatch.setattr(mod, "search_core", Broken)
    mod.smoke_probe({"current": {"round": 1}}, None)  # must not raise
