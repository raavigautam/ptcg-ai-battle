"""tools/train_value_model.py: boards -> group ablation -> exported weights that agent/value_model.py loads."""

import json
import random
import sys
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")  # CI installs only ruff and pytest
pytest.importorskip("sklearn")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import extract_value_features as ev
import train_value_model as tvm
from test_value_features import G_ATTACKS, G_TABLE, gboard

vf = ev.vf


def setup_function():
    vf._table, vf._attacks = dict(G_TABLE), dict(G_ATTACKS)


def teardown_function():
    vf._table = None
    vf._attacks = None


def dataset(tmp_path, n_games=120):
    rng = random.Random(3)
    rows = []
    for g in range(n_games):
        op_hp = rng.choice([30, 60, 130])
        won = int(rng.random() < (0.8 if op_hp <= 60 else 0.3))
        for t in (1, 3, 5):
            o = gboard(op_hp=op_hp)
            o["current"].update(turn=t, firstPlayer=0, yourIndex=0)
            board = ev.zlib.compress(json.dumps(vf.compact(o, 0)).encode())
            rows.append((vf.extract(o, 0), won, 0.0, 0, t, g, 0, ev.SRC_KAGGLE, 0.0, board, ""))
    path = tmp_path / "d.npz"
    ev.save(path, rows, set(), [""], {})
    return path


def test_ablation_exports_weights_the_agent_loads(tmp_path, monkeypatch):
    path = dataset(tmp_path)
    monkeypatch.setattr(tvm, "OUT", tmp_path / "out")
    monkeypatch.setattr(sys, "argv", ["x", str(path), "--ablation", "--hidden", "8", "--vocab", "4",
                                      "--val-frac", "0.3"])
    assert tvm.main() == 0
    report = json.loads((tmp_path / "out" / "value_model_report.json").read_text())
    assert report["ablation"][0]["features"] == "base" and len(report["ablation"]) == 6
    assert report["numpy_vs_sklearn"] < 1e-4
    model = tvm.value_model.ValueModel.load(tmp_path / "out" / "value_weights.npz")
    assert list(model.groups) == report["groups"]
    o = gboard()
    assert 0.0 <= model.value(o, 0) <= 1.0


def test_vocab_comes_from_training_boards_only():
    a = vf.compact(gboard(), 0)
    b = json.loads(json.dumps(a))
    b["current"]["players"][0]["active"][0]["id"] = 99
    assert tvm.make_vocab([a, b], np.array([True, False]), 5) == [10, 11]


def test_deck_archetypes_cluster_real_decks_without_chaining():
    a = list(range(1, 61))                    # archetype A
    a2 = list(range(1, 55)) + list(range(200, 206))
    b = list(range(100, 160))                 # archetype B, no overlap with A
    bridge = list(range(31, 61)) + list(range(100, 130))  # half A, half B: must not merge them
    sigs = tvm.deck_archetypes([a] * 20 + [a2] * 15 + [b] * 12 + [bridge] * 3, min_decks=10)
    assert len(sigs) == 2
    assert set(sigs[0]) == set(range(1, 55)) | set(range(55, 61))  # A's core: in >= half its decks
    assert set(sigs[1]) == set(range(100, 160))


def test_board_decks_once_per_game_and_deck_check():
    boards = []
    for t in (1, 3):
        o = vf.compact(gboard(), 0)
        o["decks"] = [[10, 11, 20, 21, 22], [11, 99]]
        o["current"]["turn"] = t
        boards.append(o)
    decks = tvm.board_decks(boards, np.array([True, True]), np.array([7, 7]), np.array([0, 0]))
    assert decks == [[10, 11, 20, 21, 22], [11, 99]]
    assert tvm.decks_match_board(boards) == 1.0


def test_deck_archetypes_keeps_every_played_cluster_up_to_the_cap():
    decks = []
    for a in range(20):  # 20 disjoint archetypes, 12 decks each
        decks += [list(range(a * 100, a * 100 + 60))] * 12
    info: dict = {}
    assert len(tvm.deck_archetypes(decks, report=info)) == 20  # not cut at 12
    assert info["clusters"] == 20 and info["coverage"] == 1.0
    assert len(tvm.deck_archetypes(decks, k=5)) == 5  # the cap still holds
