"""v11.2: a move model P(option | position) on the v11 encoder (docs/strategy/v11.2.md).

Each legal option i is scored from [v11_features.state_features, v11_features.option_features(i)] by an MLP
(ReLU hidden layers, one linear output), softmax over the options; the position's share of the first layer is
computed once per decision. A second MLP over [position, count_features(k)] scores each allowed pick count at a
multi-card pick. Trained by tools/opponent_model.py with POLICY_FEATURES=v11_features (generalist, then one
fine-tune per field deck and for ours), every decision from leaderboard games. Weights (.npz):
  s_mean, s_std, o_mean, o_std, W0, b0, W1, b1, ...    the option scorer (W0: position rows first)
  c_s_mean, c_s_std, c_o_mean, c_o_std, c_W0, ...      the count scorer
  state_names, opt_names, cnt_names                     checked against v11_features at load
"""

from pathlib import Path

import cards
import numpy as np
import v11_features as F

WEIGHTS_PATH = Path(__file__).with_name("policy_weights.npz")


def _mlp(norms, layers, ns: int, s, rows) -> np.ndarray:
    s_mean, s_std, o_mean, o_std = norms
    s = (np.asarray(s, dtype=np.float64) - s_mean) / s_std
    o = (np.atleast_2d(np.asarray(rows, dtype=np.float64)) - o_mean) / o_std
    W0, b0 = layers[0]
    h = s @ W0[:ns] + o @ W0[ns:] + b0
    if len(layers) == 1:
        return h[:, 0]
    h = np.maximum(h, 0.0)
    for W, b in layers[1:-1]:
        h = np.maximum(h @ W + b, 0.0)
    W, b = layers[-1]
    return (h @ W + b)[:, 0]


def _layers(arrays: dict, prefix: str = "") -> list:
    out, i = [], 0
    while f"{prefix}W{i}" in arrays:
        out.append((np.asarray(arrays[f"{prefix}W{i}"], dtype=np.float64),
                    np.asarray(arrays[f"{prefix}b{i}"], dtype=np.float64)))
        i += 1
    return out


class PolicyModel:
    """The v11 move model (the name matches what tools/train_deck_policy.py exports and checks)."""

    def __init__(self, arrays: dict):
        s_names, o_names = F.state_names(), list(F.OPT_NAMES)
        if [str(n) for n in arrays.get("state_names", [])] != s_names:
            raise ValueError("weights were trained on other position features")
        if [str(n) for n in arrays.get("opt_names", [])] != o_names:
            raise ValueError("weights were trained on other option features")
        self.norms = tuple(np.asarray(arrays[k], dtype=np.float64) for k in ("s_mean", "s_std", "o_mean", "o_std"))
        self.layers = _layers(arrays)
        self.ns = len(s_names)
        if (not self.layers or self.layers[0][0].shape[0] != self.ns + len(o_names)
                or self.layers[-1][0].shape[1] != 1):
            raise ValueError("weights' shapes don't match the features")
        self.deck = [int(c) for c in arrays.get("deck", [])]
        self.count_net = None
        if "c_W0" in arrays:
            if [str(n) for n in arrays.get("cnt_names", [])] != list(F.CNT_NAMES):
                raise ValueError("count weights were trained on other count features")
            norms = tuple(np.asarray(arrays[f"c_{k}"], dtype=np.float64) for k in ("s_mean", "s_std", "o_mean", "o_std"))
            layers = _layers(arrays, "c_")
            if layers[0][0].shape[0] != self.ns + F.N_CNT or layers[-1][0].shape[1] != 1:
                raise ValueError("count weights' shapes don't match the features")
            self.count_net = (norms, layers)

    @classmethod
    def load(cls, path: Path = WEIGHTS_PATH) -> "PolicyModel":
        with np.load(path) as f:
            return cls({k: f[k] for k in f.files})

    def logits(self, s, opts) -> np.ndarray:
        return _mlp(self.norms, self.layers, self.ns, s, opts)

    def count_logits(self, s, rows) -> np.ndarray:
        norms, layers = self.count_net
        return _mlp(norms, layers, self.ns, s, rows)

    def count(self, obs: dict) -> int | None:
        if self.count_net is None:
            return None
        ks = F.count_range(obs)
        if len(ks) <= 1:
            return ks[0] if ks else None
        return ks[int(np.argmax(self.count_logits(F.state_features(obs), F.count_features(obs))))]

    def probs(self, obs: dict) -> np.ndarray:
        z = self.logits(*F.features(obs))
        z = np.exp(z - z.max())
        return z / z.sum()

    def ranking(self, obs: dict) -> list[int]:
        return [int(i) for i in np.argsort(-self.probs(obs), kind="stable")]


_model: PolicyModel | None = None
_tried = False


def get() -> PolicyModel | None:
    """Our deck's shipped move model, or None (missing, mismatched or no card table)."""
    global _model, _tried
    if not _tried:
        _tried = True
        try:
            _model = PolicyModel.load() if cards.has_table() else None
        except (OSError, ValueError, KeyError):
            _model = None
    return _model
