"""Gemini records: card text quoted word for word is removed before anything reaches git."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import gemini_record

CARDS = {1: {"Card ID": "1", "Card Name": "Testmon",
             "Attack": "Put 3 damage counters on each of your opponent's Benched Pokémon. Flip a coin."}}


def test_redact_removes_quoted_card_text():
    text = "Testmon says: Put 3 damage counters on each of your opponent's Benched Pokémon. So bench less."
    out, n = gemini_record.redact(text, CARDS)
    assert n == 1
    assert "damage counters on each" not in out
    assert "[card text omitted: Testmon]" in out and "So bench less." in out


def test_short_sentences_are_kept():
    out, n = gemini_record.redact("Flip a coin.", CARDS)
    assert (out, n) == ("Flip a coin.", 0)


def test_record_writes_and_prints_the_block(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(gemini_record, "ROOT", tmp_path)
    monkeypatch.setenv("RUN_ID", "20261214-000000_test")
    path = gemini_record.record("strategy-review", "gemini-x", "## Loss causes\n- one", CARDS, source="2 games")
    out = capsys.readouterr().out
    assert path.parent == tmp_path / "reports" / "gemini"
    assert f"===== GEMINI RECORD docs/gemini/{path.name} =====" in out
    assert "===== END GEMINI RECORD =====" in out
    assert "20261214-000000_test" in path.read_text() and "## Loss causes" in path.read_text()
