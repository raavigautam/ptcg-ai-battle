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
