"""v11 step 0: the real matchup matrix (meta_report) and the pilots-vs-real comparison (field_check)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import field_check
import meta_report


def test_matchup_matrix_folds_both_seats_and_skips_mirrors():
    ms = [{"a": 1, "b": 2, "result": 1, "top": True}, {"a": 2, "b": 1, "result": 1, "top": False},
          {"a": 1, "b": 2, "result": 0.5, "top": True}, {"a": 1, "b": 1, "result": 1, "top": True},
          {"a": 3, "b": 1, "result": 0, "top": True}]
    m = {(r["a"], r["b"]): r for r in meta_report.matchup_matrix(ms, [1, 2])}
    assert set(m) == {(1, 2), (2, 1)}
    assert m[(1, 2)]["matches"] == 3 and m[(1, 2)]["win_rate"] == 0.5
    assert m[(1, 2)]["top_matches"] == 2 and m[(1, 2)]["top_win_rate"] == 0.75
    assert m[(2, 1)]["top_win_rate"] == 0.25


def test_field_check_compares_each_pair_once():
    real = [{"a": 1, "b": 2, "matches": 100, "win_rate": 0.6, "margin95": 0.1},
            {"a": 2, "b": 1, "matches": 100, "win_rate": 0.4, "margin95": 0.1},
            {"a": 1, "b": 3, "matches": 100, "win_rate": 0.3, "margin95": 0.1},
            {"a": 2, "b": 3, "matches": 100, "win_rate": 0.5, "margin95": 0.1},
            {"a": 1, "b": 4, "matches": 5, "win_rate": 0.9, "margin95": 0.3}]
    lines = [{"time": "20261217-080000", "a": "/tmp/x/meta-2", "b": "/tmp/x/meta-1", "matches": 10,
              "match_win_rate": 0.3, "errors_a": 0, "errors_b": 0},
             {"time": "20261217-080000", "a": "/tmp/x/meta-1", "b": "/tmp/x/meta-3", "matches": 10,
              "match_win_rate": 0.2},
             {"time": "20261217-080000", "a": "/tmp/x/meta-2", "b": "/tmp/x/meta-3", "matches": 10,
              "match_win_rate": 0.6},
             {"time": "20261216-000000", "a": "/tmp/x/meta-1", "b": "/tmp/x/meta-4", "matches": 10,
              "match_win_rate": 0.9}]
    res = field_check.compare(real, field_check.pilot_results(lines, "20261217-000000"), min_real=30)
    pairs = {(r["a"], r["b"]): r for r in res["pairs"]}
    assert set(pairs) == {(1, 2), (1, 3), (2, 3)}  # (1, 4): too few real matches and an old run
    assert pairs[(1, 2)]["pilot"] == 0.7 and abs(pairs[(1, 2)]["diff"] - 0.1) < 1e-9
    assert abs(res["mae"] - (0.1 + 0.1 + 0.1) / 3) < 1e-9
    assert res["spearman"] == 1.0
