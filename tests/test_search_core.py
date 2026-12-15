"""v7 search core (agent/search_core.py): hidden-card guesses and probe safety. Runs on CI."""

import importlib.util
import random
from pathlib import Path
from types import SimpleNamespace as NS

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
    mod.smoke_probe({"current": {"round": 1}}, None, [0], mod.memory_copy())  # must not raise


def sel(types=None, ctx=0, lo=1, hi=1, opts=None):
    opts = opts if opts is not None else [{"type": t} for t in types]
    return {"select": {"option": opts, "minCount": lo, "maxCount": hi, "context": ctx}}


def test_generic_policy_main_phase_order():
    core = load_core()
    R, A, E, EV, P = core.T_RETREAT, core.T_ATTACK, core.T_END, core.T_EVOLVE, core.T_PLAY
    assert core.generic_choice(sel([R, A, A, E])) == [2]  # last attack, never retreat
    assert core.generic_choice(sel([E, A, P, EV])) == [3]  # evolve first
    assert core.generic_choice(sel([R, E])) == [1]


def test_generic_policy_other_picks():
    core = load_core()
    bench = sel(ctx=core.X_TO_BENCH, lo=0, hi=3, opts=[{}] * 5)
    assert core.generic_choice(bench) == [0, 1, 2]
    discard = sel(ctx=8, lo=2, hi=4, opts=[{}] * 6)
    assert core.generic_choice(discard) == [0, 1]
    attach = sel(ctx=core.X_ATTACH_TARGET, opts=[{"area": 5}, {"area": core.A_ACTIVE}])
    assert core.generic_choice(attach) == [1]
    for o in (bench, discard, attach):
        assert core.is_valid(core.generic_choice(o), o["select"])


class FakeEngine:
    """Stand-in forward model: players alternate a decision each step; turn goes up every 2."""

    def __init__(self):
        self.steps = []

    def state(self, k):
        cur = NS(result=-1, turn=1 + k // 2, yourIndex=k % 2)
        return NS(searchId=k, observation=NS(current=cur, select=NS(option=[0, 1], minCount=1, maxCount=1)))

    def search_step(self, sid, choice):
        self.steps.append(choice)
        return self.state(sid + 1)


def test_rollout_stops_at_the_turn_and_replaces_bad_answers():
    core = load_core()
    fake = FakeEngine()
    core.api = fake
    core.to_dict = lambda o: {"current": vars(o.current), "select": {"option": [{}, {}], "minCount": 1, "maxCount": 1}}

    def bad(_d):
        raise RuntimeError("bug")

    stats = {}
    end = core.rollout(fake.state(0), 0, 4, (lambda d: [1], bad), stats)
    assert end.observation.current.turn == 4
    assert stats["decisions"] == [3, 3] and stats["policy_errors"] == 3
    assert fake.steps == [[1], [0]] * 3  # our [1]; theirs fell back to the first option
    stats = {}
    core.rollout(fake.state(0), 0, 2, (lambda d: [5], lambda d: [0]), stats)
    assert stats["invalid"] == 1
