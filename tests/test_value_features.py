"""agent/value_features.py: fixed length, perspective, hidden-info safety, speed."""

import copy
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agent"))
import value_features as vf
from test_positions import mon, obs, opp_player, player

TABLE = {1: [0, 190, 2, 2, 2, 180, 3, 3], 2: [0, 70, 1, 0, 1, 30, 1, 1], 3: [2, 0, 0, 0, 0, 0, 0, 0]}


def setup_function():
    vf._table = dict(TABLE)


def teardown_function():
    vf._table = None
    vf._attacks = None


def board():
    me = player(active=mon(1, hp=120, energies=["M", "M", "M"]), bench=[mon(1, hp=190), mon(2)], prizes=4, deck=20)
    op = opp_player(active=mon(2, hp=60, player=1, energies=["P"]))
    op["prize"] = [None] * 5
    return obs(me, op, [])


def named(o, me=0):
    return dict(zip(vf.NAMES, vf.extract(o, me), strict=True))


def test_length_and_names():
    assert len(vf.extract(board(), 0)) == vf.N_FEATURES == len(set(vf.NAMES))
    assert len(vf.extract(board(), 1)) == vf.N_FEATURES


def test_reads_the_board_from_the_right_side():
    f = named(board())
    assert f["prize_diff"] == (5 - 4) / 6
    assert f["my_act_prizes"] == 2 / 3 and f["my_act_ready"] == 1.0
    assert f["my_bench_ex"] == 1 / 5 and f["my_bench_prize_liability"] == 3 / 15
    assert f["op_act_ko_threat"] == 1.0  # our ready 180 reaches their 60 HP
    assert f["my_act_ko_threat"] == 0.0  # their ready 30 does not reach our 120 HP
    g = named(board(), me=1)
    assert g["prize_diff"] == -f["prize_diff"]
    assert g["my_act_prizes"] == f["op_act_prizes"]


def test_opponent_hand_contents_are_ignored():
    a = board()
    b = copy.deepcopy(a)
    b["current"]["players"][1]["hand"] = [{"id": 1}, {"id": 1}, {"id": 3}]
    assert vf.extract(a, 0) == vf.extract(b, 0)


def test_unknown_cards_fall_back_to_the_board():
    vf._table = {}
    f = named(board())
    assert f["my_act_prizes"] == 1 / 3  # 120/120 max HP from mon()'s default: under 190
    assert len(vf.extract(board(), 0)) == vf.N_FEATURES


def test_fast_enough_for_search_leaves():
    o = board()
    t = time.perf_counter()
    for _ in range(2000):
        vf.extract(o, 0)
    assert (time.perf_counter() - t) / 2000 < 0.0005  # well under the 2-10 ms rollout per leaf


# ---------- feature groups ----------
# rows: [kind, hp, prizes, stage, retreat, max_dmg, min_cost, max_cost, type, weak, resist, ability,
#        bench_atk, cond_atk, trainer, ace, energy_type]
G_TABLE = {
    10: [0, 120, 1, 0, 1, 70, 2, 2, 8, 2, -1, 0, 0, 0, 0, 0, -1],   # Metal attacker, weak to Fire
    11: [0, 130, 1, 0, 1, 70, 1, 1, 2, 3, 8, 1, 1, 0, 0, 0, -1],    # Fire, resists Metal, Ability, bench attack
    20: [1, 0, 0, 0, 0, 0, 0, 0, -1, -1, -1, 0, 0, 0, 1, 0, -1],    # Item
    21: [1, 0, 0, 0, 0, 0, 0, 0, -1, -1, -1, 0, 0, 0, 2, 0, -1],    # Supporter
    22: [1, 0, 0, 0, 0, 0, 0, 0, -1, -1, -1, 0, 0, 0, 4, 1, -1],    # ACE SPEC Stadium
}
G_ATTACKS = {10: [[70, [8, 0]]], 11: [[70, [2]]]}
GROUPS = ("g1", "g2", "g3")


def gboard(my_energy=(8, 0), op_hp=130, op_energy=(2,)):
    me = player(hand=[20, 20, 21], active=mon(10, hp=120, energies=list(my_energy)), bench=[mon(11)])
    op = opp_player(active=mon(11, hp=op_hp, player=1, energies=list(op_energy)))
    o = obs(me, op, [])
    o["current"]["stadium"] = [{"id": 22, "playerIndex": 1}]
    return o


def gnamed(o, groups=GROUPS, vocab=(10, 11)):
    vf._table, vf._attacks = dict(G_TABLE), dict(G_ATTACKS)
    return dict(zip(vf.names(groups, vocab), vf.extract(o, 0, groups, vocab), strict=True))


def test_names_match_values_for_every_subset():
    vf._table, vf._attacks = dict(G_TABLE), dict(G_ATTACKS)
    for groups in [(), ("g1",), ("g2",), ("g1", "g2"), GROUPS]:
        assert len(vf.extract(gboard(), 0, groups, (10, 11))) == len(vf.names(groups, (10, 11)))
    full = vf.names(GROUPS, (10, 11))
    assert len(set(full)) == len(full)
    assert vf.names(("g2",), ()) == [n for n in full if not n.startswith(("g1_", "g3_"))]


def test_g1_typed_energy_weakness_and_resistance():
    f = gnamed(gboard())
    assert f["g1_my_act_typed_ready"] == 1.0
    assert f["g1_my_act_eff_dmg"] == 40 / 400  # Metal 70 into a Metal-resistant target: 70 - 30
    assert f["g1_op_act_eff_dmg"] == 140 / 400  # Fire 70 into our Fire-weak Active: x2
    assert f["g1_my_act_ko_threat"] == 1.0  # threat to our Active: 140 >= 120 HP
    assert f["my_act_ko_threat"] == 0.0  # the base feature, on printed damage (70), misses it
    assert f["g1_op_act_ko_threat"] == 0.0  # our 40 vs their 130
    assert f["g1_my_act_weak_to_their_board"] == 1.0


def test_g1_wrong_type_energy_is_not_ready():
    f = gnamed(gboard(my_energy=(5, 5)))  # two Psychic on a {M}+C attack
    assert f["g1_my_act_typed_ready"] == 0.0 and f["g1_my_act_energy_missing"] == 1 / 4
    assert vf.missing([5, 5], [8, 0]) == 1 and vf.missing([8, 8], [8, 0]) == 0


def test_g2_hand_by_kind_abilities_and_stadium():
    f = gnamed(gboard())
    assert f["g2_my_hand_items"] == 2 / 8 and f["g2_my_hand_supporters"] == 1 / 4
    assert f["g2_my_bench_abilities"] == 1 / 5 and f["g2_op_act_ability"] == 1.0
    assert f["g2_op_act_bench_attack"] == 1.0 and f["g2_op_ready_bench_attacker"] == 1.0
    assert f["g2_stadium_theirs"] == 1.0 and f["g2_stadium_mine"] == 0.0


def test_g3_counts_and_opponent_hand_still_ignored():
    o = gboard()
    f = gnamed(o)
    assert (f["g3_my_10"], f["g3_my_11"], f["g3_op_11"], f["g3_op_10"]) == (1.0, 1.0, 1.0, 0.0)
    b = copy.deepcopy(o)
    b["current"]["players"][1]["hand"] = [{"id": 20}, {"id": 21}, {"id": 22}]
    vf._table, vf._attacks = dict(G_TABLE), dict(G_ATTACKS)
    assert vf.extract(o, 0, GROUPS, (10, 11)) == vf.extract(b, 0, GROUPS, (10, 11))


def test_compact_board_gives_the_same_features_and_drops_their_hand():
    o = gboard()
    o["current"]["players"][1]["hand"] = [{"id": 21, "serial": 5}]
    o["current"]["players"][0]["discard"] = [{"id": 20, "serial": 9, "playerIndex": 0}]
    vf._table, vf._attacks = dict(G_TABLE), dict(G_ATTACKS)
    c = vf.compact(o, 0)
    assert vf.extract(c, 0, GROUPS, (10, 11)) == vf.extract(o, 0, GROUPS, (10, 11))
    assert c["current"]["players"][1]["hand"] == [] and c["current"]["players"][0]["hand"]
    import json
    assert len(json.dumps(c)) < len(json.dumps(o))


def test_archetypes_cluster_decks_and_drop_shared_staples():
    staple = [900, 901]
    a1, a2 = [1, 2, 3, 4, *staple], [1, 2, 3, 5, *staple]
    b1, c1 = [10, 11, 12, *staple], [20, 21, 22, *staple]
    sigs = vf.archetypes([a1, b1, a2, c1], threshold=0.5, max_share=2)
    assert sigs == [(1, 2, 3, 4, 5), (10, 11, 12), (20, 21, 22)]  # staples are in all 3 clusters


def test_g4_counts_shown_cards_per_archetype_and_ignores_their_hand():
    vf._table, vf._attacks = dict(G_TABLE), dict(G_ATTACKS)
    o = gboard()
    o["current"]["players"][1]["discard"] = [{"id": 30}, {"id": 31}]
    o["current"]["players"][1]["hand"] = [{"id": 30}] * 5  # hidden: never counted
    arch = [frozenset({10, 21}), frozenset({11, 30, 31})]
    f = dict(zip(vf.names(("g4",), (), arch), vf.extract(o, 0, ("g4",), (), arch), strict=True))
    assert f["g4_my_arch0"] == 1 / vf.ARCH_EVIDENCE   # our Active 10 (hand card 21 isn't shown)
    assert f["g4_op_arch1"] == 3 / vf.ARCH_EVIDENCE   # their Active 11 + two discards
    assert f["g4_op_arch0"] == 0.0 and f["g4_op_seen"] == 3 / 20
    assert vf.extract(vf.compact(o, 0), 0, vf.GROUPS, (10,), arch) == vf.extract(o, 0, vf.GROUPS, (10,), arch)
