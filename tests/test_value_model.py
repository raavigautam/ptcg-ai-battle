"""agent/value_model.py: pure-numpy forward pass, shape checks, missing weights."""

import sys
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")  # CI installs only ruff and pytest
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agent"))
import value_features as vf
import value_model as vm


def arrays(hidden=(8, 4), seed=0):
    rng = np.random.default_rng(seed)
    sizes = [vf.N_FEATURES, *hidden, 1]
    a = {"mean": rng.random(vf.N_FEATURES), "std": rng.random(vf.N_FEATURES) + 0.5, "names": np.array(vf.NAMES)}
    for i in range(len(sizes) - 1):
        a[f"W{i}"] = rng.normal(size=(sizes[i], sizes[i + 1]))
        a[f"b{i}"] = rng.normal(size=sizes[i + 1])
    return a


def reference(a, x):
    h = (x - a["mean"]) / a["std"]
    i = 0
    while f"W{i + 1}" in a:
        h = np.maximum(h @ a[f"W{i}"] + a[f"b{i}"], 0)
        i += 1
    return 1 / (1 + np.exp(-(h @ a[f"W{i}"] + a[f"b{i}"])))[:, 0]


def test_forward_matches_reference_and_roundtrips(tmp_path):
    a = arrays()
    x = np.random.default_rng(1).random((5, vf.N_FEATURES))
    m = vm.ValueModel(a)
    assert np.allclose(m.predict(x), reference(a, x))
    np.savez(tmp_path / "w.npz", **a)
    assert np.allclose(vm.ValueModel.load(tmp_path / "w.npz").predict(x), reference(a, x))
    assert m.predict(x[0]).shape == (1,)


def test_rejects_other_features():
    a = arrays()
    a["names"] = np.array(vf.NAMES[:-1] + ["other"])
    with pytest.raises(ValueError):
        vm.ValueModel(a)
    b = arrays()
    b["W0"] = b["W0"][:-1]
    with pytest.raises(ValueError):
        vm.ValueModel(b)


def test_missing_weights_give_none(monkeypatch, tmp_path):
    monkeypatch.setattr(vm, "WEIGHTS_PATH", tmp_path / "none.npz")
    monkeypatch.setattr(vm, "_tried", False)
    monkeypatch.setattr(vm, "_model", None)
    monkeypatch.setattr(vm.ValueModel, "load", classmethod(lambda cls, path=tmp_path / "none.npz": cls(dict(np.load(path)))))
    assert vm.get() is None


def test_groups_and_vocab_come_from_the_weights():
    names = vf.names(("g2", "g3"), (7, 9))
    rng = np.random.default_rng(2)
    a = {"mean": np.zeros(len(names)), "std": np.ones(len(names)), "names": np.array(names),
         "groups": np.array(["g2", "g3"]), "vocab": np.array([7, 9]),
         "W0": rng.normal(size=(len(names), 3)), "b0": np.zeros(3), "W1": rng.normal(size=(3, 1)), "b1": np.zeros(1)}
    m = vm.ValueModel(a)
    assert m.groups == ("g2", "g3") and m.vocab == (7, 9) and m.names == names
    a["vocab"] = np.array([7, 8])
    with pytest.raises(ValueError):
        vm.ValueModel(a)


def test_shipped_model_needs_the_card_table(monkeypatch, tmp_path):
    np.savez(tmp_path / "w.npz", **arrays())
    monkeypatch.setattr(vm.ValueModel, "load", classmethod(lambda cls, path=None: cls(dict(np.load(tmp_path / "w.npz")))))
    for table, expect_model in (({}, False), ({1: [0] * 17}, True)):
        monkeypatch.setattr(vm, "_tried", False)
        monkeypatch.setattr(vm, "_model", None)
        monkeypatch.setattr(vf, "_table", table)
        assert (vm.get() is not None) is expect_model
    vf._table = None


def test_archetypes_roundtrip_through_the_weights():
    arch = (frozenset({3, 1}), frozenset({7}))
    assert vm.unpack_arch(vm.pack_arch([sorted(a) for a in arch])) == arch
    names = vf.names(("g4",), (), arch)
    rng = np.random.default_rng(3)
    a = {"mean": np.zeros(len(names)), "std": np.ones(len(names)), "names": np.array(names),
         "groups": np.array(["g4"]), "arch": vm.pack_arch([sorted(x) for x in arch]),
         "W0": rng.normal(size=(len(names), 1)), "b0": np.zeros(1)}
    m = vm.ValueModel(a)
    assert m.arch == arch and m.names == names
