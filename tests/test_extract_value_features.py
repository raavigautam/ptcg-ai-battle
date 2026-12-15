"""tools/extract_value_features.py: sampling rule, losses-only folders, output layout."""

import sys
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")  # CI installs only ruff and pytest
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import extract_value_features as ev
from test_positions import mon, obs, opp_player, player


def decision(p, turn, first=0):
    me = player(active=mon(1, hp=100), idx=p)
    op = opp_player(active=mon(2, hp=60, player=1))
    o = obs(me, op, [], turn=turn)
    o["current"].update(yourIndex=p, firstPlayer=first)
    return {"event": "decision", "player": p, "turn": turn, "obs": o}


def game(turns=4):
    lines = []
    for t in range(1, turns + 1):
        owner = 0 if t % 2 == 1 else 1
        lines += [decision(owner, t), decision(owner, t), decision(1 - owner, t)]  # 2nd and off-turn ignored
    return lines


def test_one_sample_per_turn_from_the_owner_with_its_label():
    rows = ev.samples_from_game(game(4), winner=1)
    assert [(r[3], r[4]) for r in rows] == [(0, 1), (1, 2), (0, 3), (1, 4)]
    assert [r[1] for r in rows] == [0, 1, 0, 1]
    assert all(len(x) == ev.vf.N_FEATURES for x, *_ in rows)


def test_draws_and_short_games_are_dropped():
    assert ev.samples_from_game(game(4), winner=2) == []
    assert ev.samples_from_game(game(4), winner=None) == []
    assert ev.samples_from_game(game(2), winner=0) == []


def test_turn_owner_follows_first_player():
    assert ev.turn_owner({"turn": 1, "firstPlayer": 1}) == 1
    assert ev.turn_owner({"turn": 2, "firstPlayer": 1}) == 0


def test_losses_only_folders():
    stats = {"all": [100, 40], "losses": [100, 99], "tiny_all_lost": [3, 3], "tiny_mixed": [3, 1]}
    assert ev.losses_only(stats) == {"losses", "tiny_all_lost"}


def test_save_drops_losses_only_folders(tmp_path):
    rows = [(x, y, h, p, t, 5, 0, ev.SRC_BUCKET, 0.0, bz, f) for (x, y, h, p, t, bz), f in
            zip(ev.samples_from_game(game(4), winner=0), ["a", "a", "b", "b"], strict=True)]
    s = ev.save(tmp_path / "d.npz", rows, {"b"}, ["a", "b"], {"x": 1})
    d = np.load(tmp_path / "d.npz")
    assert s["samples"] == 2 and d["X"].shape == (2, ev.vf.N_FEATURES)
    assert d["y"].tolist() == [1, 0] and d["folder"].tolist() == [0, 0]
    assert list(d["names"]) == ev.vf.NAMES
    import gzip
    import json
    with gzip.open(ev.boards_path(tmp_path / "d.npz"), "rt") as f:
        boards = [json.loads(ln) for ln in f]
    assert len(boards) == 2
    assert np.allclose(ev.vf.extract(boards[0], boards[0]["current"]["yourIndex"]), d["X"][0])


def test_boards_carry_both_decks_from_the_players_side():
    import json
    import zlib
    lines = [{"event": "start", "decks": [[1] * 60, [2] * 60]}, *game(4)]
    rows = ev.samples_from_game(lines, winner=0)
    for _x, _y, _h, p, _t, bz in rows:
        b = json.loads(zlib.decompress(bz))
        assert b["decks"] == [[1 + p] * 60, [2 - p] * 60]  # [the player's, the opponent's]
        assert len(ev.vf.extract(b, p)) == ev.vf.N_FEATURES  # features ignore the decks


def test_error_kind_groups_messages_across_episodes():
    a = ev.error_kind("error: RuntimeError: kaggle datasets download x: 429 Too Many Requests for 7712345.json")
    b = ev.error_kind("error: RuntimeError: kaggle datasets download x: 429 Too Many Requests for 7799999.json")
    assert a == b and "429" not in a and "N Too Many Requests" in a


def test_zip_member_reads_a_replay_by_file_name(tmp_path):
    import zipfile
    zp = tmp_path / "day.zip"
    with zipfile.ZipFile(zp, "w") as z:
        z.writestr("episodes/123.json", '{"steps": []}')
    assert ev.zip_member(str(zp), "123.json") == b'{"steps": []}'
    with pytest.raises(KeyError):
        ev.zip_member(str(zp), "999.json")


def test_day_batches_group_by_day_and_spread_bucket_games():
    k = [{"src": ev.SRC_KAGGLE, "ref": r, "ep": i} for i, r in enumerate(["d1"] * 3 + ["d2"] * 2)]
    b = [{"src": ev.SRC_BUCKET, "ep": 100 + i} for i in range(4)]
    batches = ev.day_batches(k + b, seed=1)
    assert [ref for ref, _ in batches] == ["d1", "d2"]
    assert [sum(s["src"] == ev.SRC_BUCKET for s in batch) for _, batch in batches] == [2, 2]
    assert {s["ref"] for s in batches[0][1] if s["src"] == ev.SRC_KAGGLE} == {"d1"}
    assert ev.day_batches(b, seed=1) == [(None, b)]


def test_day_zip_waits_after_a_rate_limit(tmp_path, monkeypatch):
    calls = []

    def fake_run(cmd, **kw):
        calls.append(cmd)
        dest = Path(cmd[cmd.index("-p") + 1])
        if len(calls) == 1:
            return ev.subprocess.CompletedProcess(cmd, 1, "", "429 Client Error: Too Many Requests")
        (dest / "day.zip").write_bytes(b"PK")
        return ev.subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(ev, "DAY_DIR", tmp_path)
    monkeypatch.setattr(ev.subprocess, "run", fake_run)
    monkeypatch.setattr(ev.time, "sleep", lambda s: None)
    assert ev.day_zip("kaggle/x-2026-12-14", waits=(1,)).name == "day.zip" and len(calls) == 2
