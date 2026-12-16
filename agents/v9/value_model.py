"""v8 learned leaf value: P(win) for the player to move, from value_features.extract.

docs/strategy/v8.md. Pure numpy (no ML framework in the submission): standardize the
feature vector with the training mean and std, then a small MLP (ReLU hidden layers, sigmoid
output). Weights come from tools/train_value_model.py as value_weights.npz:
  mean, std            (n_features,)
  W0, b0, W1, b1, ...  layer weights (in, out) and biases (out,), last layer has 1 output
  names                feature names, checked against value_features.names(groups, vocab, arch) at load
  groups, vocab        the feature groups and the card-identity vocabulary it was trained with
  arch                 g4's archetype signatures, flat, each followed by -1 (pack_arch)
"""

from pathlib import Path

import numpy as np
import value_features as vf

WEIGHTS_PATH = Path(__file__).with_name("value_weights.npz")


def pack_arch(arch) -> np.ndarray:
    return np.array([c for sig in arch for c in (*sig, -1)], dtype=np.int64)


def unpack_arch(flat) -> tuple:
    out, cur = [], []
    for c in (int(v) for v in flat):
        if c == -1:
            out.append(frozenset(cur))
            cur = []
        else:
            cur.append(c)
    return tuple(out)


class ValueModel:
    def __init__(self, arrays: dict):
        self.groups = tuple(str(g) for g in arrays.get("groups", []))
        self.vocab = tuple(int(v) for v in arrays.get("vocab", []))
        self.arch = unpack_arch(arrays.get("arch", []))
        self.names = vf.names(self.groups, self.vocab, self.arch)
        names = [str(n) for n in arrays.get("names", [])]
        if names and names != self.names:
            raise ValueError("value_weights.npz was trained on other features than value_features.names()")
        self.mean = np.asarray(arrays["mean"], dtype=np.float64)
        self.std = np.asarray(arrays["std"], dtype=np.float64)
        self.layers = []
        i = 0
        while f"W{i}" in arrays:
            self.layers.append((np.asarray(arrays[f"W{i}"], dtype=np.float64),
                                np.asarray(arrays[f"b{i}"], dtype=np.float64)))
            i += 1
        if not self.layers or self.layers[0][0].shape[0] != len(self.names) or self.layers[-1][0].shape[1] != 1:
            raise ValueError("value_weights.npz layer shapes don't match the features")

    @classmethod
    def load(cls, path: Path = WEIGHTS_PATH) -> "ValueModel":
        with np.load(path) as f:
            return cls({k: f[k] for k in f.files})

    def predict(self, x) -> np.ndarray:
        """P(win) for each row of x (n, n_features), or a single vector."""
        h = (np.atleast_2d(np.asarray(x, dtype=np.float64)) - self.mean) / self.std
        for W, b in self.layers[:-1]:
            h = np.maximum(h @ W + b, 0.0)
        W, b = self.layers[-1]
        z = np.clip(h @ W + b, -30, 30)
        return (1.0 / (1.0 + np.exp(-z)))[:, 0]

    def value(self, obs: dict, me: int) -> float:
        return float(self.predict(vf.extract(obs, me, self.groups, self.vocab, self.arch))[0])


_model: ValueModel | None = None
_tried = False


def get() -> ValueModel | None:
    """The shipped model, or None if value_weights.npz is missing or doesn't match, or the card
    table it was trained with is missing (its features would be wrong)."""
    global _model, _tried
    if not _tried:
        _tried = True
        try:
            _model = ValueModel.load() if vf.has_table() else None
        except (OSError, ValueError, KeyError):
            _model = None
    return _model
