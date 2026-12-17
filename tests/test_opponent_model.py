"""tools/opponent_model.py (v11 step 3a): timelines, rates and scoring on a synthetic match."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "agent"))
import deck_belief as db
import opponent_model as om
import value_features as vf

BASE = [9] * 50
A = BASE + [1] * 4 + [3] * 6  # player 1's real deck
B = BASE + [2] * 4 + [3] * 6
MINE = [9] * 60


def setup_function():
    vf._table = {}


def teardown_function():
    vf._table = None


def player(active, discard=(), hand=None, hand_count=6, deck=40):
    return {"active": [{"id": active, "energyCards": [], "tools": [], "preEvolution": []}], "bench": [],
            "discard": [{"id": c} for c in discard], "prize": [None] * 6, "hand": [{"id": c} for c in hand or []],
            "handCount": len(hand) if hand else hand_count, "deckCount": deck}


def decision(turn, me, p1, p0=None):
    p0 = p0 or player(9)
    return {"event": "decision", "player": me, "turn": turn, "choice": [0],
            "obs": {"current": {"turn": turn, "firstPlayer": 0, "yourIndex": me, "players": [p0, p1]}}}


def match():
    """Player 0 goes first. Player 1 plays a card 1 from hand on turn 2, nothing on turn 4."""
    hand2 = [1, 3, 9, 9, 9, 3, 9]
    lines = [
        {"event": "start", "decks": [MINE, A]},
        decision(1, 0, player(9, hand_count=7)),
        decision(2, 1, player(9, hand=hand2)),
        decision(3, 0, player(9, discard=[1], hand_count=6)),
        decision(4, 1, player(9, discard=[1], hand=[3, 9, 9, 9, 3, 9, 9])),
        {"event": "final", "obs": {"current": {"turn": 4, "firstPlayer": 0, "players": [player(9), player(9, discard=[1, 3])]}}},
    ]
    return [{"lines": lines, "winner": 0}]


def test_views_never_read_the_hidden_hand_and_keep_a_running_max():
    vs = om.views(match()[0]["lines"], 0)
    assert [v["turn"] for v in vs] == [1, 3, 1004]
    assert vs[1]["shown"] == {9: 1, 1: 1} and vs[2]["shown"] == {9: 1, 1: 1, 3: 1}
    assert all(3 not in v["shown"] for v in vs[:2])  # the 3s in player 1's hand stay hidden


def test_opponent_turns_find_cards_played_from_hand():
    turns = om.opponent_turns(match()[0]["lines"], 0)
    assert [t["turn"] for t in turns] == [2, 4]
    assert turns[0]["played"] == {1: 1} and turns[0]["h"] == 7
    assert turns[1]["played"] == {3: 1}  # shown in the final state, held at the start of turn 4
    assert om.own_turns(4, 0, 1) == 2 and om.own_turns(3, 0, 0) == 2 and om.own_turns(1, 0, 1) == 0


def test_rates_learn_reveal_and_play():
    acc = {"rev": {}, "play": {}}
    om.merge_stats(acc, om.stats_from_games(match(), [MINE, A]))
    assert acc["play"][1] == [1, 1]  # held once, played once
    assert acc["play"][3][1] == 2  # held on both turns
    rates = om.fit_rates(acc)
    assert rates.q(1, 2) > rates.q(1, 0)
    assert all(a <= b for a, b in zip(rates.reveal[1], rates.reveal[1][1:], strict=False))


def test_eval_match_reads_the_deck_and_scores_hands():
    rates = db.Rates({1: [0.4] * db.Q_TURNS, 2: [0.4] * db.Q_TURNS}, {1: 0.8})
    cat = [{"ids": B, "seats": 30, "attacker": None}, {"ids": A, "seats": 10, "attacker": None}]
    om.eval_init(cat, rates.to_json())
    res = om.eval_match(match(), [MINE, A], 0)
    reads = res["reads"]
    assert reads["prior"]["belief"]["exact"] == 0 and reads["prior"]["in_catalogue"] == 1
    assert reads["end game 1"]["belief"]["exact"] == 1 and reads["end game 1"]["belief"]["overlap"] == 60
    assert reads["end game 1"]["most_in_common"]["exact"] == 1
    assert len(res["hands"]) == 2 and res["hands"][0]["oracle uniform"]["played_p"] > 0
    agg = om.aggregate_reads([res])
    assert agg["all"]["end game 1"]["belief_exact"] == 1.0
    hands = om.aggregate_hands([res])
    assert hands["all turns"]["n"] == 2 and hands["their turn 3+"]["n"] == 0  # turn 4 is their 2nd turn
    text = om.report({"x": 1}, agg, hands, [], [{"attacker": 5, "share": 0.5}])
    assert "Deck belief" in text and "Move models" in text


def test_score_hand():
    s = om.score_hand({1: 0.5, 2: 0.1}, {1: 1}, {1: 1})
    assert s["played_p"] == 0.5 and s["hand_p"] == 0.5 and s["bce"] > 0


def test_move_model_trains_on_decision_rows_and_scores_seen_and_new_teams(tmp_path, monkeypatch):
    import random

    import pytest
    pytest.importorskip("numpy")
    import policy_features as pf
    import test_policy_model as tpm
    tpm.setup_function()
    try:
        rng = random.Random(0)
        games = []
        for _ in range(300):
            o = tpm.position()
            o["current"]["yourIndex"] = 0
            opts = o["select"]["option"]
            rng.shuffle(opts)
            label = next(i for i, x in enumerate(opts) if x.get("type") == pf.T_ATTACH and x.get("inPlayArea") == pf.A_ACTIVE)
            games.append({"event": "decision", "player": 0, "choice": [label], "obs": o})
        rows = om.decision_rows([{"lines": games}], 0, 7, "t1", 1, "train")
        assert len(rows) == 300 and rows[0]["team"] == "t1" and rows[0]["arch"] == 1
        for i, r in enumerate(rows):
            r["ep"] = i  # spread the validation split
        monkeypatch.setattr(om, "DATA_DIR", tmp_path)
        train = om.write_shards({"deck-1": rows[:240]}, 0)["deck-1"][0]
        test_rows = rows[240:]
        for r in test_rows[:30]:
            r["team"] = "t2"
        test = om.write_shards({"test-1": test_rows}, 1)["test-1"][0]
        d = om.load_shards([train])
        assert d.S.dtype.name == "float16" and len(d.label) == 240 and d.team[0] == "t1"
        job = {"name": "arch-1", "files": [train], "deck": [1] * 60, "out": str(tmp_path / "m.npz"),
               "args": {"hidden": "16", "epochs": 30, "batch": 32, "lr": 3e-3, "l2": 0.0, "patience": 30, "seed": 0},
               "tests": {1: {"files": [test], "seen_teams": ["t1"]}}}
        res = om.train_move_model(job)
        t = res["tests"]["1"]
        assert t["all"]["all"]["n"] == 60 and t["all"]["all"]["top1"] > 0.9
        assert t["seen teams"]["all"]["n"] == 30 and t["new teams"]["all"]["n"] == 30
    finally:
        tpm.teardown_function()


def test_held_out_defaults_to_ranks_7_and_8_of_the_top_8():
    field = [{"attacker": a, "seats": 100 - a} for a in range(10)]
    assert om.held_out(field, "auto") == {6, 7}
    assert om.held_out(field[:5], "auto") == {3, 4}
    assert om.held_out(field, "none") == set() and om.held_out(field, "3, 9") == {3, 9}


def test_episode_half_splits_evenly_and_stably():
    halves = [om.episode_half(e) for e in range(75000000, 75004000)]
    assert 0.45 < halves.count("pilot") / len(halves) < 0.55
    assert [om.episode_half(e) for e in range(75000000, 75000010)] == halves[:10]


def test_memory_line_never_fails():
    assert om.mem().startswith("mem: ") and "(" in om.tmp_fs()
