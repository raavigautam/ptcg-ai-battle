"""v10 (docs/strategy/v10.md): spare-copy option features and a learned pick count."""

import pytest

pytestmark = pytest.mark.skip(reason="v11.2 replaced v10's policy features in agent/ (docs/strategy/v11.2.md)")

np = pytest.importorskip("numpy")  # CI installs only ruff and pytest
import test_policy_model as tpm
import test_positions_v9 as t9
from test_policy_model import pf, pm, vf
from test_positions import card

setup_function = tpm.setup_function
teardown_function = tpm.teardown_function
clean = t9.clean  # the v9 agent fixture: real search_core, no policy
v9 = t9.v9  # agent/main.py (v10 in progress)


class CountPolicy(t9.FakePolicy):
    def __init__(self, order, k):
        super().__init__(order=order)
        self.k = k

    def count(self, o):
        if isinstance(self.k, Exception):
            raise self.k
        return self.k


def bench_pick(minc=0, maxc=3):
    o = t9.main_position()
    o["select"].update(minCount=minc, maxCount=maxc, context=5)
    return o


def test_the_count_model_sets_how_many_cards_a_multi_pick_takes(monkeypatch):
    t9.with_policy(monkeypatch, CountPolicy([2, 0, 1, 3], 1))
    assert v9.agent(bench_pick(), {}) == [2] and v9.LAST_REASON == "policy multi (count 1)"
    t9.with_policy(monkeypatch, CountPolicy([2, 0, 1, 3], 0))
    assert v9.agent(bench_pick(), {}) == []  # "bench none" is a learned answer too


def test_a_bad_or_failing_count_uses_the_fallback_count(monkeypatch):
    for k in (7, -1, None, "2", RuntimeError("boom")):
        t9.with_policy(monkeypatch, CountPolicy([2, 0, 1, 3], k))
        assert v9.agent(bench_pick(), {}) == [2, 0, 1], k  # bench picks: take all allowed
        assert "fallback count" in v9.LAST_REASON


def test_count_switch_off(monkeypatch):
    t9.with_policy(monkeypatch, CountPolicy([2, 0, 1, 3], 1))
    monkeypatch.setattr(v9, "OFF", {"policy_count"})
    assert v9.agent(bench_pick(), {}) == [2, 0, 1]


def test_spare_copies_change_the_option_vector():
    o = tpm.position()  # hand [3, 4, 5, 6]: option 2 plays the Item (id 4)
    i_hand, i_last = pf.OPT_NAMES.index("src_copies_hand"), pf.OPT_NAMES.index("src_last_copy")
    f1 = pf.option_features(o, 2)
    assert f1[i_hand] == 0.25 and f1[i_last] == 1.0
    o["current"]["players"][0]["hand"].append(card(4, 0))
    o["current"]["players"][0]["discard"] = [card(4, 0)]
    f2 = pf.option_features(o, 2)
    assert f2[i_hand] == 0.5 and f2[i_last] == 0.0
    assert f2[pf.OPT_NAMES.index("src_copies_discard")] == 0.25
    assert len(f2) == pf.N_OPT


def test_count_features_one_row_per_allowed_count():
    o = tpm.position()
    o["select"].update(minCount=1, maxCount=3, context=5)
    rows = pf.count_features(o)
    assert pf.count_range(o) == [1, 2, 3] and len(rows) == 3 and all(len(r) == pf.N_CNT for r in rows)
    o["select"].update(minCount=0, maxCount=99)
    assert pf.count_range(o) == list(range(9))  # capped by the 8 options


def count_arrays(seed=1, hidden=(8,)):
    rng = np.random.default_rng(seed)
    ns, nc = len(pf.state_names()), pf.N_CNT
    a = tpm.arrays()
    a.update({"c_s_mean": np.zeros(ns), "c_s_std": np.ones(ns), "c_o_mean": np.zeros(nc), "c_o_std": np.ones(nc),
              "cnt_names": np.array(pf.CNT_NAMES)})
    sizes = [ns + nc, *hidden, 1]
    for i in range(len(sizes) - 1):
        a[f"c_W{i}"] = rng.normal(size=(sizes[i], sizes[i + 1]))
        a[f"c_b{i}"] = rng.normal(size=sizes[i + 1])
    return a


def test_policy_model_loads_the_count_net_and_picks_the_best_count(tmp_path):
    a = count_arrays()
    o = tpm.position()
    o["select"].update(minCount=0, maxCount=3, context=5)
    m = pm.PolicyModel(a)
    z = m.count_logits(pf.state_features(o), pf.count_features(o))
    assert m.count(o) == pf.count_range(o)[int(np.argmax(z))]
    np.savez(tmp_path / "w.npz", **a)
    assert pm.PolicyModel.load(tmp_path / "w.npz").count(o) == m.count(o)
    assert pm.PolicyModel(tpm.arrays()).count(o) is None  # v9-style weights: no count model
    bad = count_arrays()
    bad["cnt_names"] = np.array(pf.CNT_NAMES[:-1] + ["other"])
    with pytest.raises(ValueError):
        pm.PolicyModel(bad)


def test_v9_weights_are_refused_by_v10_features():
    """v10's option vector is longer: the committed v9 weights must not load into it (the agent
    then plays the generic fallback until retrained, never wrong features)."""
    vf._table = None
    with np.load(t9.ROOT / "agents" / "v9" / "policy_weights.npz") as f:
        a = {k: f[k] for k in f.files}
    with pytest.raises(ValueError):
        pm.PolicyModel(a)
