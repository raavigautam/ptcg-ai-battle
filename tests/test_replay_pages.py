"""Replay pages build from a synthetic replay; runs without data/ (CI)."""

import gzip
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import replay_pages


def player(active_hp, bench=(), hand=None):
    p = {"active": [{"id": 1, "hp": active_hp, "maxHp": 90, "energies": [3]}] if active_hp else [],
         "bench": [{"id": 2, "hp": 70, "maxHp": 70, "energies": []} for _ in bench],
         "benchMax": 5, "prize": [{}] * 6, "handCount": 3, "deckCount": 40}
    if hand is not None:
        p["hand"] = [{"id": c} for c in hand]
    return p


def write_replay(path: Path, winner: int, a_seat: int = 0):
    lines = [
        {"event": "start", "decks": [[1] * 20 + [3] * 40, [2] * 20 + [3] * 40], "reverse": False},
        {"event": "decision", "player": 0, "turn": 1, "choice": [1], "reason": "test </script> reason", "ms": 0.1,
         "obs": {"current": {"turn": 1, "yourIndex": 0, "players": [player(90, hand=[3, 1]), player(90, [1])],
                             "energyAttached": False, "supporterPlayed": False},
                 "select": {"context": 0, "option": [{"type": 13, "attackId": 5}, {"type": 14}]}, "logs": []}},
        {"event": "final", "obs": {"current": {"turn": 2, "players": [player(0), player(90)]},
                                   "logs": [{"type": 23, "result": winner, "reason": 3}]}},
        {"event": "result", "winner": winner, "a_seat": a_seat, "agents": ["agent", "first"]},
    ]
    with gzip.open(path, "wt") as f:
        for ln in lines:
            f.write(json.dumps(ln) + "\n")


def test_builds_index_and_game_pages_for_wins_and_losses(tmp_path):
    src = tmp_path / "run1"
    src.mkdir()
    write_replay(src / "m0000_g0_aseat0.jsonl.gz", winner=1)
    write_replay(src / "m0000_g1_aseat0.jsonl.gz", winner=0)
    out = tmp_path / "out"
    games = replay_pages.build(src, out)
    assert sorted(g["result"] for g in games) == ["lost", "won"]
    page = (out / "games" / "m0000_g0_aseat0.html").read_text()
    assert "Our deck (60 cards)" in page and "Opponent deck (60 cards)" in page
    assert "</script> reason" not in page  # embedded JSON can't close the script tag
    data = json.loads(page.split('id="data">')[1].split("</script>")[0])
    assert data["steps"][-1]["ctx"] == "GAME OVER"
    assert data["steps"][0]["opts"] == ["ATTACK #5", "END"]
    index = (out / "index.html").read_text()
    assert "games/m0000_g1_aseat0.html" in index
    links = {g["stem"]: f"https://example.invalid/{g['stem']}" for g in games}
    signed = replay_pages.write_index(out, links, name="index-private.html").read_text()
    assert "https://example.invalid/m0000_g0_aseat0" in signed


def test_old_replay_without_decks(tmp_path):
    src = tmp_path / "run2"
    src.mkdir()
    path = src / "m0001_g0_aseat1.jsonl.gz"
    write_replay(path, winner=1, a_seat=1)
    with gzip.open(path, "rt") as f:
        lines = [json.loads(x) for x in f]
    with gzip.open(path, "wt") as f:
        for ln in lines[1:]:  # drop the start event, like replays from before decks were logged
            f.write(json.dumps(ln) + "\n")
    games = replay_pages.build(src, tmp_path / "out")
    assert games[0]["result"] == "won"
    assert "Not recorded in this replay" in (tmp_path / "out" / "games" / "m0001_g0_aseat1.html").read_text()


def test_flag_shortcut():
    games = [{"result": "lost", "tags": {"attack & pass": 2}, "end": "KO"}]
    index = replay_pages.index_page("test", games, {}, None)
    assert 'data-flag="attack &amp; pass"' in index
    assert "attack &amp; pass · 1/1" in index
    assert "encodeURIComponent(tag)" in index
    assert "includes(focusTag)" in replay_pages.GAME_JS
