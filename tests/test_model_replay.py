"""tools/model_replay.py's report and tools/model_replay_view.py's page, on a fake re-run file (no engine)."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import model_replay
import model_replay_view


def fake(path: Path) -> None:
    recs = []
    for g, won in enumerate([True, False]):
        for t in (2, 4):
            recs.append({"episode": "1", "game": g, "won": won, "match_won": False, "turn": t, "context": 0,
                         "options": 3, "multi": False, "has_input": True, "opt_types": [7, 13, 14],
                         "played": [1], "now": [1], "policy_top": [0], "secs": 0.5, "reason": "policy </script>",
                         "prediction": {"win": 0.8, "ko": 0.7, "prizes": 1.4, "reply_prizes": 0.2, "damage": 120},
                         "same_now": True, "same_policy": False, "turn_first_main": True, "played_type": 13,
                         "actual": {"prizes_taken": 0, "reply_prizes": 2, "damage": 60, "kos": 0, "attacked": True},
                         "turn_search": {"cands": [[0], [1]], "means": {"0": 0.5, "1": 0.6}, "chosen": [1],
                                         "changed": True, "worlds": 3}})
    path.write_text("".join(json.dumps(r) + "\n" for r in recs))


def test_report_and_page(tmp_path, capsys):
    p = tmp_path / "r.jsonl"
    fake(p)
    model_replay.report(str(p))
    out = capsys.readouterr().out
    assert "4 decisions, 1 episodes" in out
    assert "predicted KO >= 0.6 and no KO: 2 of 2" in out
    page = model_replay_view.build(str(p))
    assert page.startswith("<!DOCTYPE html>")
    assert "__DATA__" not in page
    assert "</script>\"" not in page  # data can't close the script tag
    assert '"t":4' in page


def test_worlds_report_counts_paired_worlds():
    import model_replay as mr
    recs = [{"multi": False, "context": 0, "turn_search": {"worlds": 3, "pairs": {"1": 3, "2": 1}, "cands": [[0], [1], [2]]}},
            {"multi": False, "context": 0, "turn_search": {"skipped": "no world completed", "worlds": 0}},
            {"multi": False, "context": 0, "turn_search": {"skipped": "one candidate"}},
            {"multi": True, "context": 8, "turn_search": {"worlds": 1, "pairs": {"1": 1}}}]
    out = mr.worlds_report(recs)
    assert out["main"] == {"calls": 3, "ran": 2, "paired2": 0.5} and out["multi"]["paired2"] == 0.0


def test_lab_keeps_every_dataset(tmp_path):
    import model_replay_view as v
    src = tmp_path / "r.jsonl"
    src.write_text(json.dumps({"episode": 1, "game": 0, "turn": 3, "won": True, "match_won": True, "context": 0,
                               "multi": False, "options": 2, "played": [0], "now": [0]}) + "\n")
    lab = tmp_path / "lab"
    v.lab(str(lab), str(src), "a", "first")
    v.build(str(src))
    (tmp_path / "page.html").write_text(v.build(str(src)))
    v.lab(str(lab), str(tmp_path / "page.html"), "b", "second")
    m = json.loads((lab / "datasets.json").read_text())
    assert [x["id"] for x in m["sets"]] == ["a", "b"] and m["default"] == "b"
    assert "const D=window.__D;" in (lab / "lab.js").read_text() and "__DATA__" not in (lab / "lab.js").read_text()
    assert 'id="dsPick"' in (lab / "index.html").read_text()
