import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from railway.run_report import build


def test_match(tmp_path):
    logs = tmp_path / "logs"
    logs.mkdir()
    record = {
        "a": "agent",
        "b": "first",
        "match_w": 2,
        "match_l": 1,
        "match_d": 1,
        "matches": 4,
        "errors_a": 0,
        "errors_b": 0,
        "fallbacks_a": 0,
        "fallbacks_b": 0,
        "avg_ms_a": 1,
        "max_ms_a": 3,
        "paired": {"rate": 0.625, "margin95": 0.2, "pairs": 2},
    }
    (logs / "runs.jsonl").write_text((json.dumps(record) + "\n") * 100 + "{")
    build(tmp_path, 1, 90)
    s = (logs / "summary.md").read_text()
    assert "INCOMPLETE" in s and "62.5% ± 20.0%" in s and len(s.split()) < 500
    m = json.loads((logs / "metrics.json").read_text())
    assert len(m["matches"]) == 100 and m["warnings"] == ["logs/runs.jsonl"]


def test_audit_and_losses(tmp_path):
    logs = tmp_path / "logs"
    logs.mkdir()
    (logs / "battery-audit.json").write_text(
        json.dumps({"days": [["day", 4, 3]], "errors": {"bad": 1}, "stats": {}})
    )
    folder = tmp_path / "reports" / "test"
    folder.mkdir(parents=True)
    games = [{"result": r, "tags": {"miss": 3}} for r in ("won", "lost")]
    (folder / "games.json").write_text(json.dumps({"games": games}))
    src = tmp_path / "replays" / "test"
    src.mkdir(parents=True)
    for i in range(2):
        (src / f"{i}.jsonl.gz").touch()
    build(tmp_path, 0, 3)
    s = (logs / "summary.md").read_text()
    assert "Command succeeded" in s and "3 completed" in s and "miss (1)" in s
    assert "Exact 60 · 0 wins in 0" in s


def test_playbook_summary(tmp_path):
    logs = tmp_path / "logs"
    logs.mkdir()
    report = {
        "paired_delta": {"mean": 0.1, "bootstrap95": [-0.1, 0.3]},
        "battery-playbook": {"blank_stages": {"attack_selected": 4}},
    }
    (logs / "playbook-check.json").write_text(json.dumps(report))
    build(tmp_path, 0, 3)
    summary = (logs / "summary.md").read_text()
    assert "attack chosen 4" in summary and "no attack offered 0" in summary
    assert "-10.0% to +30.0%" in summary
