"""Strategy review builds its prompt from replays; no network, no data/ (CI)."""

import gzip
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import strategy_review as sr


def write(path: Path, winner: int, a_seat: int = 0):
    lines = [{"event": "start", "decks": [[1] * 60, [2] * 60], "reverse": False},
             {"event": "result", "winner": winner, "a_seat": a_seat, "agents": ["us", "them"]}]
    with gzip.open(path, "wt") as f:
        f.writelines(json.dumps(ln) + "\n" for ln in lines)


def test_picks_only_lost_games(tmp_path):
    write(tmp_path / "a_g0.jsonl.gz", winner=1)
    write(tmp_path / "a_g1.jsonl.gz", winner=0)
    write(tmp_path / "a_g2.jsonl.gz", winner=2)  # draw
    games = sr.lost_games([tmp_path], 0)
    assert [p.name for p, _ in games] == ["a_g0.jsonl.gz"]


def test_prompt_has_rules_cards_and_games(tmp_path):
    write(tmp_path / "a_g0.jsonl.gz", winner=1)
    games = sr.lost_games([tmp_path], 0)
    cards = {1: {"Card ID": "1", "Card Name": "Ours"}, 2: {"Card ID": "2", "Card Name": "Theirs"}}
    prompt = sr.build_prompt(games, [tmp_path], cards)
    assert "===== agent/main.py =====" in prompt and "def agent" in prompt
    assert "Card Name: Theirs" in prompt and "60x Theirs" in prompt
    assert "LOST GAME a_g0.jsonl.gz" in prompt


def test_answer_text():
    assert sr.answer_text({"candidates": [{"content": {"parts": [{"text": "a"}, {"text": "b"}]}}]}) == "ab"
    assert "no answer" in sr.answer_text({"promptFeedback": {"blockReason": "X"}})


def test_prompt_with_docs_asks_to_check_them(tmp_path):
    write(tmp_path / "a_g0.jsonl.gz", winner=1)
    doc = tmp_path / "findings.md"
    doc.write_text("Lead: benching Basics")
    prompt = sr.build_prompt(sr.lost_games([tmp_path], 0), [tmp_path], {}, [doc])
    assert "## Documented findings checked" in prompt
    assert "Lead: benching Basics" in prompt
    assert "## Documented findings checked" not in sr.build_prompt(sr.lost_games([tmp_path], 0), [tmp_path], {})


def test_ask_gemini_retries_quota_and_overload(monkeypatch):
    import io
    import urllib.error

    calls, waits = [], []

    def fake_urlopen(req, timeout):
        calls.append(1)
        if len(calls) < 3:
            raise urllib.error.HTTPError("u", [429, 503][len(calls) - 1], "busy", {}, io.BytesIO(b""))
        return io.BytesIO(b'{"candidates": []}')

    monkeypatch.setattr(sr.urllib.request, "urlopen", fake_urlopen)
    assert sr.ask_gemini("p", "m", "k", sleep=waits.append) == {"candidates": []}
    assert waits == list(sr.RETRY_WAITS)


def test_ask_gemini_does_not_retry_other_errors(monkeypatch):
    import io
    import urllib.error

    import pytest

    def fake_urlopen(req, timeout):
        raise urllib.error.HTTPError("u", 404, "no", {}, io.BytesIO(b""))

    monkeypatch.setattr(sr.urllib.request, "urlopen", fake_urlopen)
    with pytest.raises(urllib.error.HTTPError):
        sr.ask_gemini("p", "m", "k", sleep=lambda s: None)
