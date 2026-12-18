"""v11.2: the v11 value model (docs/strategy/v11.md 4.6, v11.2.md), pure numpy.

From one player's side, v11_features.state_features(obs, me) -> an MLP trunk (ReLU) -> two heads:
  win      P(this player wins the game), logistic
  prizes   prizes this player takes and prizes the opponent takes over the next two turns (each / 3)
Trained by tools/train_v11_value.py on top players' leaderboard games (daily datasets), split by episode.
Weights: v11_value.npz (s_mean, s_std, W0, b0, ... trunk; Wwin, bwin; Wpz, bpz; state_names).
The chain (chain.py) blends `value` with its race layer; without the file the race alone gives win.
"""

from pathlib import Path

import cards
import numpy as np
import v11_features as F

WEIGHTS_PATH = Path(__file__).with_name("v11_value.npz")


class ValueModel:
    def __init__(self, arrays: dict):
        if [str(n) for n in arrays.get("state_names", [])] != F.state_names():
            raise ValueError("v11_value.npz was trained on other features")
        self.mean = np.asarray(arrays["s_mean"], dtype=np.float64)
        self.std = np.asarray(arrays["s_std"], dtype=np.float64)
        self.trunk, i = [], 0
        while f"W{i}" in arrays:
            self.trunk.append((np.asarray(arrays[f"W{i}"], dtype=np.float64), np.asarray(arrays[f"b{i}"], dtype=np.float64)))
            i += 1
        self.win = (np.asarray(arrays["Wwin"], dtype=np.float64), np.asarray(arrays["bwin"], dtype=np.float64))
        self.pz = (np.asarray(arrays["Wpz"], dtype=np.float64), np.asarray(arrays["bpz"], dtype=np.float64))
        if self.mean.shape != (len(F.state_names()),) or not self.trunk:
            raise ValueError("v11_value.npz shapes don't match the features")

    @classmethod
    def load(cls, path: Path = WEIGHTS_PATH) -> "ValueModel":
        with np.load(path) as f:
            return cls({k: f[k] for k in f.files})

    def hidden(self, X) -> np.ndarray:
        h = (np.atleast_2d(np.asarray(X, dtype=np.float64)) - self.mean) / self.std
        for W, b in self.trunk:
            h = np.maximum(h @ W + b, 0.0)
        return h

    def predict(self, X) -> tuple[np.ndarray, np.ndarray]:
        """(win probabilities (n,), prizes (n, 2): ours and theirs over the next two turns)."""
        h = self.hidden(X)
        z = (h @ self.win[0] + self.win[1])[:, 0]
        return 1.0 / (1.0 + np.exp(-np.clip(z, -30, 30))), 3.0 * (h @ self.pz[0] + self.pz[1])

    def value(self, obs: dict, me: int) -> float:
        return float(self.predict([F.state_features(obs, me)])[0][0])

    def prizes(self, obs: dict, me: int) -> tuple[float, float]:
        p = self.predict([F.state_features(obs, me)])[1][0]
        return float(p[0]), float(p[1])


_model: ValueModel | None = None
_tried = False


def get() -> ValueModel | None:
    """The shipped model, or None (missing, mismatched or no card table)."""
    global _model, _tried
    if not _tried:
        _tried = True
        try:
            _model = ValueModel.load() if cards.has_table() else None
        except (OSError, ValueError, KeyError):
            _model = None
    return _model
