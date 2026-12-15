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
    assert report["ablation"][0]["features"] == "base" and len(report["ablation"]) == 4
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
