"""v11 assembly (docs/strategy/v11.md section 14): agent/main.py wires the deck belief, step 3a's move
models, step 3b's chain and step 4's whole-turn search, each optional and each failure falling back."""

import importlib.util
import json
import random
import sys
from types import SimpleNamespace as NS

import pytest

pytestmark = pytest.mark.skip(reason="v11.2 replaced v11's search_core / 2-ply assembly in agent/ (docs/strategy/v11.2.md)")
from test_positions import ATTACK, END, ROOT, mon, obs, player

pytest.importorskip("numpy")
sys.path.insert(0, str(ROOT / "agent"))
import deck_belief
import search_core as real_core

spec = importlib.util.spec_from_file_location("agent_v11", ROOT / "agent" / "main.py")
v11 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(v11)

PLAY = {"type": 7, "index": 0, "area": 2}


def position(live=False):
    me = player(active=mon(849, hp=210), bench=[mon(848, hp=70)])
    them = player(active=mon(9002, hp=110, player=1), idx=1)
    o = obs(me, them, [PLAY, PLAY, ATTACK, END], turn=20)
    return {**o, "search_begin_input": "x"} if live else o


class FakeCore:
    """search_core stand-in: real generic_choice; search() records its v11 hooks."""

    api = True
    VALUE_SCALE = 1000.0
    generic_choice = staticmethod(real_core.generic_choice)
    to_dict = staticmethod(real_core.to_dict)
    seen_counts = staticmethod(real_core.seen_counts)

    def __init__(self, pick=0):
        self.pick, self.calls, self.logs, self._rng = pick, [], [], random.Random(0)

    def leaf_model(self):
        return None

    def load_prior(self):
        return []

    def opponent_deck(self, *_a):
        return [7] * 60

    def log_search(self, rec):
        self.logs.append(rec)

    def search(self, obs_, deck, cands, base, ours_factory, budget, theirs_fn, **hooks):
        self.calls.append({"cands": list(cands), "budget": budget, **hooks, "opp": theirs_fn()})
        return self.pick, {"worlds": 2, "means": {str(i): 0.0 for i in cands}}


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    core = FakeCore()
    monkeypatch.setattr(v11, "OFF", set())
    monkeypatch.setattr(v11, "search_core", core)
    monkeypatch.setattr(v11, "policy_model", None)
    monkeypatch.setattr(v11, "chain", None)
    monkeypatch.setattr(v11, "turn_search", None)
    monkeypatch.setattr(v11, "read_deck", lambda _c=None: [849] * 60)
    monkeypatch.setattr(v11, "_SHARED", {"folder": str(ROOT / "agent"), "mp": None, "mp_loaded": True,
                                          "belief_data": None, "belief_loaded": True})
    v11._MATCH.update(opp_seen={}, belief=None, first=None, ranked=None)
    v11._memory.update(v11.PER_GAME, round=None)
    return core


def test_turn_search_move_is_played_and_logged(monkeypatch, clean):
    seen = {}

    def decide(o, ctx, budget):
        seen.update(ctx=ctx, budget=budget)
        return [2], {"cands": [0, 2], "means": {"0": 0.4, "2": 0.6}, "worlds": 5,
                     "prediction": {"win": 0.6, "ko": 0.5, "damage": 120, "junk": "x"}}
    monkeypatch.setattr(v11, "turn_search", NS(decide=decide))
    assert v11.agent(position(live=True), {}) == [2]
    assert v11.LAST_REASON.startswith("turn search")
    assert v11.LAST_PREDICTION == {"win": 0.6, "ko": 0.5, "damage": 120.0}
    ctx = seen["ctx"]
    assert ctx.default == real_core.generic_choice(position()) and ctx.my_deck == [849] * 60
    assert ctx.deadline > 0 and 0 < seen["budget"] <= v11.MAX_S
    assert callable(ctx.ours) and callable(ctx.theirs_for) and callable(ctx.sample_opp_deck)
    assert ctx.ours_probs(position()) is None and ctx.root is not None  # no policy here
    assert ctx.sample_opp_deck() == [7] * 60  # no belief: v7's guess
    assert clean.calls == []  # the 2-ply search isn't run once the turn search decided


@pytest.mark.parametrize("decide", [
    lambda o, c, b: ([9], {}),  # invalid
    lambda o, c, b: (None, {}),  # no view
    lambda o, c, b: 1 / 0,  # crash
])
def test_bad_turn_search_falls_back_to_the_two_ply_search(monkeypatch, clean, decide):
    monkeypatch.setattr(v11, "turn_search", NS(decide=decide))
    clean.pick = 3
    assert v11.agent(position(live=True), {}) == [3]
    assert len(clean.calls) == 1


def test_two_ply_search_gets_move_models_and_chain_hooks(monkeypatch, clean):
    class MP:
        def policy_for(self, deck):
            return lambda o: [0]
    monkeypatch.setattr(v11, "_SHARED", {**v11._SHARED, "mp": MP(), "mp_loaded": True})
    monkeypatch.setattr(v11, "move_policy", object())
    monkeypatch.setattr(v11, "chain", NS(predict=lambda o, me, root=None: {"win": 0.75, "ko": 1.0}))
    v11.agent(position(live=True), {})
    call = clean.calls[0]
    assert call["theirs_policy"] is v11.theirs_policy and callable(call["leaf_fn"])
    assert call["leaf_fn"](position(), 0) == pytest.approx(0.5 * 1000)
    assert v11.LAST_PREDICTION == {"ko": 1.0, "win": 0.75}
    assert v11.theirs_policy([1] * 60) is v11.theirs_policy([1] * 60)  # one policy per deck
    monkeypatch.setattr(v11, "OFF", {"chain", "move_model"})
    v11.agent(position(live=True), {})
    assert clean.calls[1]["theirs_policy"] is None and clean.calls[1]["leaf_fn"] is None


def test_broken_chain_falls_back(monkeypatch):
    monkeypatch.setattr(v11, "chain", NS(predict=lambda *a: 1 / 0))
    assert v11.leaf_dict(position(), 0) == {}
    assert v11.leaf_fn_for(position())(position(), 0) is None
    assert v11.agent(position(live=True), {}) in ([0], [1], [2], [3])


def test_belief_drives_the_opponent_list(monkeypatch, clean):
    a, b = [1] * 4 + [5] * 56, [2] * 4 + [6] * 56
    data = ([{"ids": a, "seats": 1}, {"ids": b, "seats": 50}], deck_belief.Rates())
    monkeypatch.setattr(v11, "_SHARED", {**v11._SHARED, "belief_data": data})
    o = position(live=True)
    o["current"]["players"][1]["discard"] = [{"id": 1}, {"id": 1}, {"id": 5}]
    v11.agent(o, {})
    assert v11._MATCH["belief"] is not None and v11._MATCH["first"] == 1  # turn 20 is ours: we went second
    assert clean.calls[0]["opp"] == a  # the cards shown outweigh b's bigger prior
    assert v11.opp_hand_probs(o)
    v11.start_game()
    assert v11._MATCH["belief"].games  # game 1's evidence carries into game 2


def test_deck_request_resets_the_match():
    v11._MATCH.update(opp_seen={1: 2}, belief="x", first=0)
    assert v11.agent({"select": None}, {}) == [849] * 60
    assert v11._MATCH["opp_seen"] == {} and v11._MATCH["belief"] is None


def test_budget_targets_and_hard_stop():
    used = 0.0
    for done in range(60):
        used += v11.decision_budget(used, done)
    assert 150 <= used <= v11.TARGET_S + 1
    assert v11.decision_budget(v11.HARD_STOP_S, 5) == 0.0
    assert v11.decision_budget(0, 0) <= v11.MAX_S


def test_vendored_move_policy_matches_tools(tmp_path):
    """agent/move_policy.py plays as tools/move_policy.py; without models it plays generic."""
    import move_policy
    mp = move_policy.MovePolicy(tmp_path)  # no index.json
    o = position()
    assert mp.choose(o, [849] * 60) == real_core.generic_choice(o)
    (tmp_path / "index.json").write_text(json.dumps({"decks": {}, "generic": None}))
    assert move_policy.MovePolicy(tmp_path).policy_for([1] * 60)(o) == real_core.generic_choice(o)


def test_search_core_hooks_play_their_model_and_score_with_the_chain():
    from test_search_core import FakeSearch, fake_core
    core = fake_core({0: 100, 1: 100, 2: 0})
    core.evaluate = lambda d, me, leaf=None: d["v"]
    decks = []

    def theirs(deck):
        decks.append(deck)
        return core.generic_choice
    obs3 = {"current": {"yourIndex": 0, "turn": 3}, "select": {"option": [{}, {}, {}]}}
    core.to_dict = lambda o: {"v": o.current.value, "current": {"result": -1}}
    idx, info = core.search(obs3, [], [0, 1, 2], 0, lambda: None, 0.05, lambda: [4] * 60,
                            theirs_policy=theirs, leaf_fn=lambda d, me: 900.0 if d["v"] == 0 else 0.0)
    assert idx == 2 and decks and decks[0] == [4] * 60 and info["leaf"].get("chain")
    assert isinstance(core.api, FakeSearch)


def test_deck_is_mega_lopunny_ex():
    ids = [int(x) for x in (ROOT / "agent" / "deck.csv").read_text().split()]
    assert len(ids) == 60 and ids.count(849) == 3
    assert ids == [int(x) for x in (ROOT / "decks" / "mega_lopunny.csv").read_text().split()]


def test_chain_gets_root_none_for_the_real_position_and_the_root_at_leaves(monkeypatch, clean):
    roots = []
    monkeypatch.setattr(v11, "chain", NS(predict=lambda o, me, root=None: roots.append(root) or {"win": 0.5}))
    o = position(live=True)
    v11.agent(o, {})
    assert roots and roots[0] is None  # LAST_PREDICTION: forward prediction from the real position
    clean.calls[0]["leaf_fn"](position(), 0)
    assert roots[-1] is not None and roots[-1]["select"] == o["select"]  # leaves: deltas from the decision
