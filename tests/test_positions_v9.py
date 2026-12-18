"""v9 (docs/strategy/v9.md, owner 2026-12-16): the Ogerpon / Kangaskhan deck with no card rules.
The policy prior plays every single pick; the search may replace its move at high-leverage
picks; a tiny generic fallback plays everything else and every pick without a policy."""

import importlib.util
import sys

import pytest

pytestmark = pytest.mark.skip(reason="v11.2 replaced v9's policy in agent/ (docs/strategy/v11.2.md)")
from test_positions import ATTACK, END, ROOT, mon, obs, player

pytest.importorskip("numpy")
sys.path.insert(0, str(ROOT / "agent"))
import policy_features
import search_core as real_core

spec = importlib.util.spec_from_file_location("agent_v9", ROOT / "agent" / "main.py")
v9 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(v9)

PLAY = {"type": 7, "index": 0, "area": 2}
OGERPON, KANGASKHAN = 96, 756


class FakePolicy:
    def __init__(self, order=None, boom=False):
        self.order, self.boom = order, boom

    def ranking(self, o):
        if self.boom:
            raise RuntimeError("policy boom")
        n = len(o["select"]["option"])
        return list(self.order) if self.order is not None else list(range(n))[::-1]


class FakeCore:
    """Stand-in search_core: real generic_choice, `pick` is what search() returns (or raises)."""

    api = True
    generic_choice = staticmethod(real_core.generic_choice)

    def __init__(self, pick):
        import random
        self.pick, self.calls, self.logs, self._rng = pick, [], [], random.Random(0)

    def decision_budget(self, used, done=0):
        return 1.0

    def load_prior(self):
        return []

    def opponent_deck(self, *_a):
        return []

    def seen_counts(self, cur, p, me):
        return {}

    def log_search(self, rec):
        self.logs.append(rec)

    def search(self, obs_, deck, cands, base, ours_factory, budget, theirs_fn, **_v11_hooks):
        self.calls.append((list(cands), base))
        if isinstance(self.pick, Exception):
            raise self.pick
        self.ours = ours_factory()
        return self.pick, {"worlds": 3, "means": {str(i): float(i) for i in cands}}


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.setattr(v9, "OFF", set())
    monkeypatch.setattr(v9, "search_core", real_core)
    monkeypatch.setattr(v9, "policy_features", policy_features)
    monkeypatch.setattr(v9, "read_deck", lambda _c=None: [1] * 60)
    v9._memory.update(v9.PER_GAME, round=None)
    with_policy(monkeypatch, None)


def with_policy(monkeypatch, model):
    class PM:
        @staticmethod
        def get():
            return model
    monkeypatch.setattr(v9, "policy_model", PM)


def main_position(live=False):
    me = player(active=mon(OGERPON, hp=210), bench=[mon(KANGASKHAN, hp=300)])
    them = player(active=mon(9002, hp=110, player=1), idx=1)
    o = obs(me, them, [PLAY, PLAY, ATTACK, END], turn=20)
    return {**o, "search_begin_input": "x"} if live else o


def test_no_card_rules_are_left():
    for name in ("POKEMON", "score_main", "Board", "decide", "METAGROSS", "choose_other"):
        assert not hasattr(v9, name), name


def test_the_policy_plays_single_picks(monkeypatch):
    with_policy(monkeypatch, FakePolicy(order=[2, 0, 1, 3]))
    assert v9.agent(main_position(), {}) == [2] and v9.LAST_REASON == "policy"


def test_without_a_policy_the_generic_fallback_plays(monkeypatch):
    generic = real_core.generic_choice(main_position())
    assert v9.agent(main_position(), {}) == generic and v9.LAST_REASON == "generic"
    with_policy(monkeypatch, FakePolicy(order=[2, 0, 1, 3]))
    monkeypatch.setattr(v9, "OFF", {"policy_model"})
    assert v9.agent(main_position(), {}) == generic
    monkeypatch.setattr(v9, "OFF", set())
    with_policy(monkeypatch, FakePolicy(boom=True))
    assert v9.agent(main_position(), {}) == generic
    with_policy(monkeypatch, FakePolicy(order=[0, 0, 1]))  # not a ranking: ignored
    assert v9.agent(main_position(), {}) == generic


def test_multi_card_picks_take_the_policy_top_k_with_the_fallback_count(monkeypatch):
    with_policy(monkeypatch, FakePolicy(order=[2, 0, 1, 3]))
    o = main_position()
    o["select"].update(maxCount=2, context=5)  # a bench pick: the fallback takes all allowed (2)
    assert real_core.generic_choice(o) == [0, 1]
    assert v9.agent(o, {}) == [2, 0] and v9.LAST_REASON == "policy multi (fallback count 2)"
    o["select"].update(minCount=1, maxCount=3, context=8)  # a discard: the fallback takes as few as allowed (1)
    assert v9.agent(o, {}) == [2]
    o["select"].update(minCount=0)  # nothing has to go: nothing goes, as the fallback plays it
    assert v9.agent(o, {}) == real_core.generic_choice(o) == []


def test_multi_card_picks_use_the_fallback_when_switched_off(monkeypatch):
    with_policy(monkeypatch, FakePolicy(order=[2, 0, 1, 3]))
    monkeypatch.setattr(v9, "OFF", {"policy_multi"})
    o = main_position()
    o["select"].update(maxCount=2, context=5)
    assert v9.agent(o, {}) == [0, 1] and v9.LAST_REASON == "generic"
    single = main_position()
    assert v9.agent(single, {}) == [2]  # single picks keep the policy


def test_search_rollouts_play_the_policy_at_multi_card_picks(monkeypatch):
    with_policy(monkeypatch, FakePolicy(order=[2, 0, 1, 3]))
    o = main_position()
    o["select"].update(maxCount=2, context=5)
    assert v9.ours_policy(o) == [2, 0]


def test_goes_first():
    me, them = player(active=mon(OGERPON)), player(active=mon(9002, player=1), idx=1)
    o = obs(me, them, [{"type": v9.T_NO}, {"type": v9.T_YES}], turn=0)
    o["select"]["context"] = v9.X_GO_FIRST
    assert v9.agent(o, {}) == [1]


def test_search_compares_the_policy_move_with_its_next_options(monkeypatch):
    core = FakeCore(3)
    monkeypatch.setattr(v9, "search_core", core)
    with_policy(monkeypatch, FakePolicy(order=[2, 0, 1, 3]))
    assert v9.agent(main_position(live=True), {}) == [3]
    assert core.calls == [([2, 0, 1, 3], 2)]
    assert v9.LAST_REASON == "search: option 3 over policy's 2"
    assert v9.LAST_SEARCH["base"] == 2 and v9.LAST_SEARCH["chosen"] == 3 and v9.LAST_SEARCH["policy"]
    assert core.ours(main_position()) == [2]  # rollouts: the policy plays our single picks
    monkeypatch.setattr(v9, "OFF", {"policy_rollout"})
    assert core.ours(main_position()) == real_core.generic_choice(main_position())


def test_search_failure_keeps_the_default_move(monkeypatch):
    monkeypatch.setattr(v9, "search_core", FakeCore(RuntimeError("boom")))
    with_policy(monkeypatch, FakePolicy(order=[2, 0, 1, 3]))
    assert v9.agent(main_position(live=True), {}) == [2] and "search failed" in v9.LAST_REASON


def test_search_record_is_cleared_each_move(monkeypatch):
    monkeypatch.setattr(v9, "search_core", FakeCore(0))
    v9.agent(main_position(live=True), {})
    assert v9.LAST_SEARCH is not None
    v9.agent(main_position(), {})
    assert v9.LAST_SEARCH is None


def test_a_new_game_restarts_the_search_clock():
    v9.agent(main_position(), {})
    v9._memory["clock"] = 50.0
    o = main_position()
    o["current"]["turn"] = 2
    v9.agent(o, {})
    assert v9._memory["clock"] < 1.0


def test_v9_deck_is_the_ogerpon_kangaskhan_toolbox():
    ids = [int(x) for x in (ROOT / "agents" / "v9" / "deck.csv").read_text().split()]
    assert len(ids) == 60 and ids.count(OGERPON) == 4 and ids.count(KANGASKHAN) == 2
    assert ids == [int(x) for x in (ROOT / "decks" / "ogerpon_kangaskhan.csv").read_text().split()]
