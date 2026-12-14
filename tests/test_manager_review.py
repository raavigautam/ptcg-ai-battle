"""Manager review builds its prompt from analyst records and docs; no network, no data/ (CI)."""

import gzip
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import manager_review as mr


def test_cited_games_most_cited_first(tmp_path):
    a = tmp_path / "a.md"
    a.write_text("ep1_g0 T3, ep2_g1 T5, ep2_g1 T7")
    b = tmp_path / "b.md"
    b.write_text("see ep2_g1 and ep3_g2")
    assert mr.cited_games([a, b])[0] == "ep2_g1"
    assert set(mr.cited_games([a, b])) == {"ep1_g0", "ep2_g1", "ep3_g2"}


def test_find_replay_and_prompt(tmp_path):
    game = tmp_path / "ep2_g1_aseat0.jsonl.gz"
    with gzip.open(game, "wt") as f:
        f.write(json.dumps({"event": "result", "winner": 1, "a_seat": 0}) + "\n")
    assert mr.find_replay("ep2_g1", [tmp_path]) == game
    assert mr.find_replay("ep9_g0", [tmp_path]) is None
    rec = tmp_path / "flash.md"
    rec.write_text("Cause: thin bench, ep2_g1 T3")
    prompt = mr.build_prompt([rec], [], [game])
    assert "## Verdicts" in prompt and "## Next steps" in prompt
    assert "Analyst record: flash.md" in prompt and "Cause: thin bench" in prompt
    assert "Spot-check game ep2_g1_aseat0.jsonl.gz" in prompt
    assert "## Spec" in prompt  # working rules from CLAUDE.md
