"""v9 step 3 (docs/strategy/v9.md): the policy prior picks the search's candidates and plays our
single picks in its rollouts; switched off, missing or failing, the agent is v8."""

import sys

import pytest
from test_positions import END, ROOT, mon, obs, player, v1
from test_positions_v7 import FakeCore, attack_position, fresh, gross

pytest.importorskip("numpy")
sys.path.insert(0, str(ROOT / "agent"))
import policy_features


class FakePolicy:
    def __init__(self, order=None, boom=False):
        self.order, self.boom = order, boom

    def ranking(self, o):
        if self.boom:
            raise RuntimeError("policy boom")
        n = len(o["select"]["option"])
        return list(self.order) if self.order is not None else list(range(n))[::-1]


def with_policy(monkeypatch, model):
    class PM:
        @staticmethod
        def get():
            return model
    monkeypatch.setattr(v1, "policy_model", PM)
    monkeypatch.setattr(v1, "policy_features", policy_features)
    monkeypatch.setattr(v1, "OFF", set())


def main_position(n=4):
    me = player(active=gross(), bench=[mon(v1.BELDUM)])
    them = player(active=mon(9002, hp=110, player=1), idx=1)
    opts = [{"type": v1.T_PLAY, "index": 0}] * (n - 2) + [{"type": v1.T_ATTACK, "attackId": 1}, END]
    return obs(me, them, opts, turn=20)


def test_candidates_follow_the_policy_with_v6s_move_first(monkeypatch):
    with_policy(monkeypatch, FakePolicy(order=[3, 1, 0, 2]))
    assert v1.search_candidates(main_position(), 2, v1.memory_copy()) == [2, 3, 1, 0]


def test_without_policy_or_switched_off_candidates_are_v8s(monkeypatch):
    with_policy(monkeypatch, None)
    v8 = v1.search_candidates(main_position(), 2, v1.memory_copy())
    with_policy(monkeypatch, FakePolicy(order=[3, 1, 0, 2]))
    monkeypatch.setattr(v1, "OFF", {"policy_model"})
    assert v1.search_candidates(main_position(), 2, v1.memory_copy()) == v8
    with_policy(monkeypatch, FakePolicy(boom=True))
    assert v1.search_candidates(main_position(), 2, v1.memory_copy()) == v8


def test_a_bad_ranking_is_ignored(monkeypatch):
    with_policy(monkeypatch, FakePolicy(order=[0, 0, 1]))
    assert v1.policy_rank(main_position()) is None


def test_rollout_policy_uses_the_prior_at_single_picks_only(monkeypatch):
    with_policy(monkeypatch, FakePolicy(order=[3, 1, 0, 2]))
    play = v1.rules_policy(v1.memory_copy())
    assert play(main_position()) == [3]
    multi = main_position()
    multi["select"]["maxCount"] = 2
    assert play(multi) == v1.decide(multi, v1.memory_copy())[0]
    monkeypatch.setattr(v1, "OFF", {"policy_rollout"})
    assert v1.rules_policy(v1.memory_copy())(main_position()) == v1.decide(main_position(), v1.memory_copy())[0]


def test_search_record_is_kept_for_the_replay_and_cleared_each_move(monkeypatch):
    core = fresh(monkeypatch, 1)
    core.search = lambda o, deck, cands, v6, f, b, t: (1, {"worlds": 3, "means": {"0": 1.0, "1": 50.0}})
    with_policy(monkeypatch, None)
    v1.agent(attack_position(), {})
    assert v1.LAST_SEARCH == {"cands": [0, 1], "means": {"0": 1.0, "1": 50.0}, "v6": 0, "chosen": 1, "worlds": 3,
                              "policy": False}
    pos = attack_position()
    del pos["search_begin_input"]
    v1.agent(pos, {})
    assert v1.LAST_SEARCH is None


def test_policy_play_switch_replaces_v6s_move(monkeypatch):
    fresh(monkeypatch, 0)
    monkeypatch.setattr(v1, "search_core", FakeCore(0))
    monkeypatch.setattr(v1, "searchable", lambda o: False)
    with_policy(monkeypatch, FakePolicy(order=[1, 0]))
    assert v1.agent(attack_position(), {}) == [0]  # switch off: v6 attacks
    monkeypatch.setattr(v1, "POLICY_PLAY", True)
    assert v1.agent(attack_position(), {}) == [1] and v1.LAST_REASON.startswith("policy: option 1")
    with_policy(monkeypatch, FakePolicy(boom=True))
    assert v1.agent(attack_position(), {}) == [0]
