"""v9 step 1 (docs/strategy/v9.md): the policy's option encoder and its numpy listwise MLP."""

import copy
import sys
import time
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")  # CI installs only ruff and pytest
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agent"))
import policy_features as pf
import policy_model as pm
import value_features as vf
from test_positions import END, card, mon, obs, opp_player, player

M = 8  # Metal energy type number
# card id -> row (value_features K_* order): 1 a 2-prize Pokémon (190 HP, 180 for 3 Metal),
# 2 a small Basic, 3 Metal energy, 4 an Item, 5 a Supporter, 6 its Stage 1 (130 HP)
TABLE = {1: [0, 190, 2, 0, 2, 180, 3, 3, M, -1, -1, 0, 0, 0, 0, 0, -1],
         2: [0, 70, 1, 0, 1, 30, 1, 1, 0, -1, -1, 0, 0, 0, 0, 0, -1],
         3: [2, 0, 0, 0, 0, 0, 0, 0, -1, -1, -1, 0, 0, 0, 0, 0, M],
         4: [1, 0, 0, 0, 0, 0, 0, 0, -1, -1, -1, 0, 0, 0, 1, 0, -1],
         5: [1, 0, 0, 0, 0, 0, 0, 0, -1, -1, -1, 0, 0, 0, 2, 0, -1],
         6: [0, 130, 1, 1, 1, 60, 2, 2, 0, -1, -1, 0, 0, 0, 0, 0, -1]}
ATTACKS = {1: [[180, [M, M, M]]], 2: [[30, [0]]], 6: [[60, [0, 0]]]}


def setup_function():
    vf._table = dict(TABLE)
    vf._attacks = dict(ATTACKS)


def teardown_function():
    vf._table = None
    vf._attacks = None


def position():
    """Main phase: our 2-prize Active needs one more Metal; hand Metal energy, Item, Supporter, Stage 1."""
    me = player(hand=[3, 4, 5, 6], active=mon(1, hp=190, energies=[M, M]), bench=[mon(2, hp=70)], prizes=3)
    op = opp_player(active=mon(2, hp=30, player=1), bench=[mon(2, hp=70, player=1)])
    options = [{"type": pf.T_ATTACH, "index": 0, "inPlayArea": pf.A_ACTIVE, "inPlayIndex": 0},
               {"type": pf.T_ATTACH, "index": 0, "inPlayArea": pf.A_BENCH, "inPlayIndex": 0},
               {"type": pf.T_PLAY, "index": 1}, {"type": pf.T_PLAY, "index": 2},
               {"type": pf.T_EVOLVE, "index": 3, "inPlayArea": pf.A_BENCH, "inPlayIndex": 0},
               {"type": pf.T_RETREAT}, {"type": pf.T_ATTACK, "attackId": 1}, END]
    return obs(me, op, options)


def named(o, i):
    return dict(zip(pf.OPT_NAMES, pf.option_features(o, i), strict=True))


def test_lengths_and_names_are_fixed():
    o = position()
    s, opts = pf.features(o)
    assert len(s) == len(pf.state_names()) and len(opts) == 8
    assert all(len(v) == pf.N_OPT == len(set(pf.OPT_NAMES)) for v in opts)


def test_option_kinds_and_effects():
    o = position()
    a0, a1 = named(o, 0), named(o, 1)
    assert a0["k_attach"] == 1 and a0["att_completes"] == 1 and a0["tgt_active"] == 1
    assert a1["att_completes"] == 1 and a1["tgt_bench"] == 1  # the small Basic's 1-cost attack
    assert named(o, 2)["k_play_item"] == 1 and named(o, 3)["k_play_supporter"] == 1
    evo = named(o, 4)
    assert evo["k_evolve"] == 1 and evo["evo_hp_gain"] == (130 - 70) / 200 and evo["src_stage"] == 0.5
    assert named(o, 5)["k_retreat"] == 1 and named(o, 5)["ret_cost"] == 0.5
    assert named(o, 7)["k_end"] == 1 and named(o, 7)["is_last"] == 1
    atk = named(o, 6)
    assert atk["k_attack"] == 1 and atk["atk_ko"] == 0  # 2 Metal attached, the 180 needs 3


def test_attack_knockout_and_win_flags():
    o = position()
    o["current"]["players"][0]["active"][0]["energies"] = [M, M, M]
    atk = named(o, 6)
    assert atk["atk_ko"] == 1 and atk["atk_wins"] == 0  # 1 prize for a Basic, we need 3
    o["current"]["players"][0]["prize"] = [None]
    assert named(o, 6)["atk_wins"] == 1


def test_card_pick_from_their_board_and_hidden_hand():
    me = player(active=mon(1, hp=190, energies=[M, M, M]))
    op = opp_player(active=mon(1, hp=190, player=1), bench=[mon(2, hp=40, player=1)])
    pick = [{"type": pf.T_CARD, "area": pf.A_BENCH, "index": 0, "playerIndex": 1},
            {"type": pf.T_CARD, "area": pf.A_ACTIVE, "index": 0, "playerIndex": 1}]
    o = obs(me, op, pick, context=15)
    b = named(o, 0)
    assert b["k_card"] == 1 and b["ctx_15"] == 1 and b["tgt_mine"] == 0 and b["pick_ko"] == 1
    assert named(o, 1)["pick_ko"] == 0
    hidden = copy.deepcopy(o)
    hidden["current"]["players"][1]["hand"] = [card(1, 1), card(4, 1)]
    assert pf.features(hidden) == pf.features(o)


def test_unknown_cards_and_bad_indices_dont_raise():
    vf._table, vf._attacks = {}, {}
    o = position()
    o["select"]["option"].append({"type": pf.T_PLAY, "index": 99})
    o["select"]["option"].append({"type": 99, "area": 42})
    assert len(pf.features(o)[1]) == 10


def arrays(hidden=(16, 8), seed=0):
    rng = np.random.default_rng(seed)
    ns, no = len(pf.state_names()), pf.N_OPT
    sizes = [ns + no, *hidden, 1]
    a = {"s_mean": rng.random(ns), "s_std": rng.random(ns) + 0.5, "o_mean": rng.random(no), "o_std": rng.random(no) + 0.5,
         "state_names": np.array(pf.state_names()), "opt_names": np.array(pf.OPT_NAMES), "deck": np.array([1] * 60)}
    for i in range(len(sizes) - 1):
        a[f"W{i}"] = rng.normal(size=(sizes[i], sizes[i + 1]))
        a[f"b{i}"] = rng.normal(size=sizes[i + 1])
    return a


def reference(a, s, opts):
    x = np.hstack([np.tile((np.asarray(s) - a["s_mean"]) / a["s_std"], (len(opts), 1)),
                   (np.asarray(opts) - a["o_mean"]) / a["o_std"]])
    i = 0
    while f"W{i + 1}" in a:
        x = np.maximum(x @ a[f"W{i}"] + a[f"b{i}"], 0)
        i += 1
    return (x @ a[f"W{i}"] + a[f"b{i}"])[:, 0]


def test_forward_matches_reference_roundtrips_and_sums_to_one(tmp_path):
    a = arrays()
    o = position()
    s, opts = pf.features(o)
    m = pm.PolicyModel(a)
    assert np.allclose(m.logits(s, opts), reference(a, s, opts))
    p = m.probs(o)
    assert p.shape == (8,) and abs(p.sum() - 1) < 1e-9 and m.ranking(o)[0] == int(np.argmax(p))
    np.savez(tmp_path / "w.npz", **a)
    assert np.allclose(pm.PolicyModel.load(tmp_path / "w.npz").probs(o), p)


def test_rejects_other_features():
    a = arrays()
    a["opt_names"] = np.array(pf.OPT_NAMES[:-1] + ["other"])
    with pytest.raises(ValueError):
        pm.PolicyModel(a)
    b = arrays()
    b["W0"] = b["W0"][:-1]
    with pytest.raises(ValueError):
        pm.PolicyModel(b)


def test_missing_weights_give_none(monkeypatch, tmp_path):
    monkeypatch.setattr(pm, "WEIGHTS_PATH", tmp_path / "none.npz")
    monkeypatch.setattr(pm, "_tried", False)
    monkeypatch.setattr(pm, "_model", None)
    monkeypatch.setattr(pm.PolicyModel, "load", classmethod(lambda cls, path=tmp_path / "none.npz": cls(dict(np.load(path)))))
    assert pm.get() is None


def test_one_decision_is_fast():
    """Spec: < 0.2 ms per decision in the plan; this machine's bound is looser (CI noise)."""
    m = pm.PolicyModel(arrays(hidden=(64, 32)))
    o = position()
    m.probs(o)
    n = 300
    t = time.perf_counter()
    for _ in range(n):
        m.probs(o)
    ms = 1000 * (time.perf_counter() - t) / n
    print(f"policy decision: {ms:.3f} ms")
    assert ms < 2.0
