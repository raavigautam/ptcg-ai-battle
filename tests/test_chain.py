"""agent/chain.py (v11 step 3b): damage matrix, walls, attack -> prizes -> race -> win, root->leaf
diffs, never raising, speed. Hand-built boards with a stand-in card table (no card data needed)."""

import copy
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agent"))
import chain
import value_features as vf
from test_positions import mon, obs, opp_player, player

# rows: [kind, hp, prizes, stage, retreat, max_dmg, min_cost, max_cost, type, weak, resist, ability,
#        bench_atk, cond_atk, trainer, ace, energy_type]
TABLE = {
    10: [0, 120, 1, 0, 1, 70, 2, 2, 8, 2, -1, 0, 0, 0, 0, 0, -1],    # Metal, weak to Fire
    11: [0, 130, 1, 0, 1, 70, 1, 1, 2, 3, 8, 0, 0, 0, 0, 0, -1],     # Fire, resists Metal
    12: [0, 230, 2, 0, 2, 200, 3, 3, 6, -1, -1, 0, 0, 0, 0, 0, -1],  # Fighting ex
    13: [0, 140, 1, 1, 3, 0, 0, 0, 6, -1, -1, 1, 0, 0, 0, 0, -1],    # a wall (no attacks)
    30: [2, 0, 0, 0, 0, 0, 0, 0, -1, -1, -1, 0, 0, 0, 0, 0, 8],      # Metal energy
    31: [2, 0, 0, 0, 0, 0, 0, 0, -1, -1, -1, 0, 0, 0, 0, 0, 6],      # Fighting energy
    40: [1, 0, 0, 0, 0, 0, 0, 0, -1, -1, -1, 0, 0, 0, 2, 0, -1],     # a Supporter (gust in tests)
}
ATTACKS = {10: [[70, [8, 0]]], 11: [[70, [2]]], 12: [[200, [6, 6, 0]]]}


def setup_function():
    vf._table = dict(TABLE)
    vf._attacks = dict(ATTACKS)
    chain.set_tables({})


def teardown_function():
    vf._table = None
    vf._attacks = None
    chain.set_tables(None)


def m(cid, hp=None, energies=(), p=0):
    out = mon(cid, hp=hp, energies=energies, player=p)
    out["maxHp"] = TABLE[cid][1]
    if hp is None:
        out["hp"] = out["maxHp"]
    return out


def board(my_active, op_active, my_bench=(), op_bench=(), hand=(), turn=4, first=1, **cur):
    me = player(hand=hand, active=my_active, bench=my_bench, prizes=6)
    op = opp_player(active=op_active, bench=op_bench)
    op["hand"] = []
    op["handCount"] = 5
    o = obs(me, op, [], turn=turn, **cur)
    o["current"]["firstPlayer"] = first
    return o


def entry(entries, a, t):
    return next((e for e in entries if e["attacker"] == a and e["target"] == t), None)


def test_matrix_weakness_and_knockout():
    # turn 4, first player 1: the even turn is ours (player 0)
    o = board(m(11, energies=[2]), m(10, hp=120, p=1))
    e = entry(chain.matrix(o, 0), (4, 0), (4, 0))
    assert e["dmg"] == 140 and e["ko"] and e["needs"] == [] and e["prizes"] == 1


def test_matrix_resistance_and_one_attachment_away():
    o = board(m(10, energies=[8]), m(11, p=1), hand=[30])
    e = entry(chain.matrix(o, 0), (4, 0), (4, 0))
    assert e["dmg"] == 40 and e["needs"] == ["attach"] and e["missing_energy"] == 1
    attached = board(m(10, energies=[8]), m(11, p=1), hand=[30], energyAttached=True)
    assert entry(chain.matrix(attached, 0), (4, 0), (4, 0)) is None
    wrong_type = board(m(12, energies=[6]), m(11, p=1), hand=[30])  # Metal can't pay a Fighting cost
    assert entry(chain.matrix(wrong_type, 0), (4, 0), (4, 0)) is None


def test_matrix_bench_attacker_needs_a_retreat():
    o = board(m(13, energies=[0, 0, 0]), m(10, p=1), my_bench=[m(11, energies=[2])])
    e = entry(chain.matrix(o, 0), (5, 0), (4, 0))
    assert e["needs"] == ["retreat"] and e["ko"]
    poor = board(m(13), m(10, p=1), my_bench=[m(11, energies=[2])])  # retreat cost 3, no energy
    assert entry(chain.matrix(poor, 0), (5, 0), (4, 0)) is None


def test_gust_comes_from_the_learned_gust_ids():
    o = board(m(11, energies=[2]), m(12, p=1), op_bench=[m(10, p=1)], hand=[40])
    assert entry(chain.matrix(o, 0), (4, 0), (5, 0)) is None
    chain.set_tables({"gust_ids": [40]})
    e = entry(chain.matrix(o, 0), (4, 0), (5, 0))
    assert e["needs"] == ["gust"] and e["ko"]


def test_wall_table_cuts_damage_by_attacker_class():
    o = board(m(11, energies=[2]), m(10, p=1))
    chain.set_tables({"wall": {"10": [1.0, 0.0, 50]}})  # takes nothing from ex attackers only
    assert entry(chain.matrix(o, 0), (4, 0), (4, 0))["dmg"] == 140
    ex = board(m(12, energies=[6, 6, 6]), m(10, p=1))
    assert entry(chain.matrix(ex, 0), (4, 0), (4, 0)) is None
    f = dict(zip(chain.FEATURES, chain.attack_features(ex, 0)[0], strict=True))
    assert f["wall_now"] == 1.0 and f["ko_any"] == 0.0


def test_theirs_side_assumes_a_hidden_hand_may_hold_energy():
    o = board(m(10, energies=[8]), m(10, energies=[8], p=1))
    e = entry(chain.matrix(o, 0, side="theirs"), (4, 0), (4, 0))
    assert e["needs"] == ["attach"] and e["dmg"] == 70


def test_predict_keys_ranges_and_knockout_raises_prizes():
    weak = board(m(10, energies=[8]), m(12, p=1))
    strong = board(m(11, energies=[2]), m(10, hp=120, p=1))
    pw, ps = chain.predict(weak, 0), chain.predict(strong, 0)
    for p in (pw, ps):
        assert {"win", "prize_diff", "damage", "ko", "prizes", "reply_prizes"} <= set(p)
        assert 0 <= p["win"] <= 1 and 0 <= p["ko"] <= 1 and p["damage"] >= 0
    assert ps["ko"] > pw["ko"] and ps["prizes"] > pw["prizes"] and ps["damage"] > pw["damage"]
    assert ps["prize_diff"] > pw["prize_diff"]


def test_first_players_first_turn_cannot_attack():
    o = board(m(11, energies=[2]), m(10, p=1), turn=1, first=0)
    assert chain.predict(o, 0)["ko"] == 0.0


def test_race_and_win_without_value_model(monkeypatch):
    monkeypatch.setattr(chain, "direct_value", lambda o, me: None)
    ahead = board(m(11, energies=[2]), m(10, hp=120, p=1))
    ahead["current"]["players"][1]["prize"] = [None]  # they need 1... we need 6
    ahead["current"]["players"][0]["prize"] = [None]
    behind = copy.deepcopy(ahead)
    behind["current"]["players"][0]["prize"] = [None] * 6
    a, b = chain.predict(ahead, 0), chain.predict(behind, 0)
    assert a["race"]["my_need"] == 1 and b["race"]["my_need"] == 6
    assert a["win"] > b["win"]


def test_empty_bench_behind_a_knockout_is_an_instant_win():
    o = board(m(11, energies=[2]), m(10, hp=120, p=1))
    att = chain.attack_layer(o, 0)
    race = chain.race_layer(o, 0, att)
    assert race["instant_win"] == att["ko"] > 0
    o2 = board(m(11, energies=[2]), m(10, hp=120, p=1), op_bench=[m(13, p=1)])
    assert chain.race_layer(o2, 0, chain.attack_layer(o2, 0))["instant_win"] == 0.0


def test_win_is_the_value_model_without_fitted_tables(monkeypatch):
    monkeypatch.setattr(chain, "direct_value", lambda o, me: 0.73)
    p = chain.predict(board(m(11, energies=[2]), m(10, p=1)), 0)
    assert abs(p["win"] - 0.73) < 1e-6 and p["v_direct"] == 0.73


def test_root_to_leaf_is_exact():
    root = board(m(11, energies=[2]), m(10, p=1), op_bench=[m(13, p=1)])
    leaf = copy.deepcopy(root)
    lp = leaf["current"]["players"]
    lp[1]["active"] = [lp[1]["bench"].pop(0)]  # their Active knocked out, the wall promoted
    lp[1]["active"][0]["hp"] = 100  # and hit for 40 later... counted as damage on the survivor
    lp[0]["prize"] = [None] * 5
    lp[1]["prize"] = [None] * 6
    p = chain.predict(leaf, 0, root=root)
    assert p["ko"] == 1.0 and p["prizes"] == 1.0 and p["reply_prizes"] == 0.0
    assert p["damage"] == 120 + 40 and p["prize_diff"] == 1.0


def test_decided_game():
    o = board(m(11), m(10, p=1))
    o["current"]["result"] = 0
    assert chain.predict(o, 0)["win"] == 1.0 and chain.predict(o, 1)["win"] == 0.0


def test_never_raises():
    p = chain.predict({"current": {"players": None}}, 0)
    assert p["win"] == 0.5 and "error" in p
    o = board(m(11, energies=[2]), m(10, p=1))
    o["current"]["players"][1]["active"] = [{"id": None}]
    assert 0 <= chain.predict(o, 0)["win"] <= 1


def test_tables_file_with_other_features_is_ignored(tmp_path, monkeypatch):
    path = tmp_path / "chain_tables.json"
    path.write_text('{"features": ["x"], "rate": 9}')
    monkeypatch.setattr(chain, "TABLES_PATH", path)
    chain.set_tables(None)
    assert chain.tables()["rate"] == chain.DEFAULT_RATE


def test_fast_enough_for_search_leaves(monkeypatch):
    monkeypatch.setattr(chain, "direct_value", lambda o, me: 0.5)  # the value model is timed with it
    o = board(m(11, energies=[2]), m(12, p=1), my_bench=[m(10, energies=[8, 8]), m(12, energies=[6])],
              op_bench=[m(10, p=1), m(11, p=1), m(13, p=1)], hand=[30, 31, 40])
    t = time.perf_counter()
    for _ in range(500):
        chain.predict(o, 0)
    assert (time.perf_counter() - t) / 500 < 0.001
