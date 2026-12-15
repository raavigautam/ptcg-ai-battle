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
