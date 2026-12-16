"""tools/meta_report.py: archetypes by main attacker, win rates, modal lists."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "agent"))
import meta_report as mr
import value_features as vf

# 1: Stage 2 ex (2 prizes), 2: Basic, 3: Basic ex (2 prizes, Stage 0), 9: energy
TABLE = {1: [0, 280, 2, 2], 2: [0, 70, 1, 0], 3: [0, 200, 2, 0], 9: [2, 0, 0, 0]}


def setup_function():
    vf._table = dict(TABLE)


def teardown_function():
    vf._table = None


def test_main_attacker_prefers_prizes_then_copies_then_stage():
    assert mr.main_attacker([1, 1, 3, 3, 3, 2] + [9] * 54) == 3  # same prizes: more copies wins
    assert mr.main_attacker([1, 1, 1, 3, 3, 3] + [9] * 54) == 1  # tie on copies: higher stage
    assert mr.main_attacker([9] * 60) is None


def test_summarize_win_rates_and_lists():
    a = [1, 1, 1] + [9] * 57
    b = [3, 3, 3] + [9] * 57
    seats = ([{"deck": a, "team": "x", "result": 1, "top": True}] * 3 + [{"deck": a, "team": "y", "result": 0, "top": False}]
             + [{"deck": b, "team": "z", "result": 0, "top": True}] * 4)
    g = mr.summarize(seats, 2, {1: "Big", 3: "Small"})
    assert [x["attacker"] for x in g] == [1, 3]
    assert g[0]["win_rate"] == 0.75 and g[0]["top_win_rate"] == 1.0 and g[0]["teams"] == 2
    assert g[0]["modal_deck"] == sorted(a) and g[0]["best_top_deck"] == sorted(a) and g[1]["best_top_deck"] is None
    assert g[0]["share"] == 0.5
    assert "Big (1)" in mr.report(g, {}, {1: "Big"}, a)
