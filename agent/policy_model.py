"""v9 learned policy prior P(a | s): a listwise MLP over the legal options, in pure numpy.

docs/strategy/v9.md. Each option i is scored from [state(s), option(s, a_i)]
(policy_features.py) by a small MLP (ReLU hidden layers, one linear output); a softmax over the
options gives P(a_i | s). The state's share of the first layer is computed once per decision.
Weights come from tools/train_deck_policy.py as policy_weights.npz:
  s_mean, s_std, o_mean, o_std   standardization of the state and option vectors
  W0, b0, W1, b1, ...            layers (in, out) and biases (out,); W0 has state rows first;
                                 the last layer has 1 output
  state_names, opt_names         checked against policy_features at load
  deck                           the 60 card ids the policy was trained for (information only)
  c_*, cnt_names                 (v10, optional) the pick-count model: the same layout over the
                                 state and policy_features.count_features, one score per count k
"""

from pathlib import Path

import numpy as np
import policy_features as pf
import value_features as vf

WEIGHTS_PATH = Path(__file__).with_name("policy_weights.npz")


def _mlp(norms, layers, ns: int, s, rows) -> np.ndarray:
    """A listwise MLP's scores: [state, row] per row; the state's share of layer 0 once."""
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


class PolicyModel:
    def __init__(self, arrays: dict):
        s_names, o_names = pf.state_names(), list(pf.OPT_NAMES)
        if [str(n) for n in arrays.get("state_names", s_names)] != s_names:
            raise ValueError("policy_weights.npz was trained on other state features")
        if [str(n) for n in arrays.get("opt_names", o_names)] != o_names:
            raise ValueError("policy_weights.npz was trained on other option features")
        self.s_mean = np.asarray(arrays["s_mean"], dtype=np.float64)
        self.s_std = np.asarray(arrays["s_std"], dtype=np.float64)
        self.o_mean = np.asarray(arrays["o_mean"], dtype=np.float64)
        self.o_std = np.asarray(arrays["o_std"], dtype=np.float64)
        self.layers = []
        i = 0
        while f"W{i}" in arrays:
            self.layers.append((np.asarray(arrays[f"W{i}"], dtype=np.float64), np.asarray(arrays[f"b{i}"], dtype=np.float64)))
            i += 1
        ns, no = len(s_names), len(o_names)
        if (not self.layers or self.layers[0][0].shape[0] != ns + no or self.layers[-1][0].shape[1] != 1
                or self.s_mean.shape != (ns,) or self.o_mean.shape != (no,)):
            raise ValueError("policy_weights.npz shapes don't match the features")
        self.ns = ns
        self.deck = [int(c) for c in arrays.get("deck", [])]
        self.count_net = None
        if "c_W0" in arrays:
            if [str(n) for n in arrays.get("cnt_names", [])] != list(pf.CNT_NAMES):
                raise ValueError("policy_weights.npz count model was trained on other count features")
            layers, i = [], 0
            while f"c_W{i}" in arrays:
                layers.append((np.asarray(arrays[f"c_W{i}"], dtype=np.float64), np.asarray(arrays[f"c_b{i}"], dtype=np.float64)))
                i += 1
            norms = [np.asarray(arrays[f"c_{k}"], dtype=np.float64) for k in ("s_mean", "s_std", "o_mean", "o_std")]
            if layers[0][0].shape[0] != ns + pf.N_CNT or layers[-1][0].shape[1] != 1 or norms[2].shape != (pf.N_CNT,):
                raise ValueError("policy_weights.npz count model shapes don't match the features")
            self.count_net = (norms, layers)

    @classmethod
    def load(cls, path: Path = WEIGHTS_PATH) -> "PolicyModel":
        with np.load(path) as f:
            return cls({k: f[k] for k in f.files})

    def logits(self, s, opts) -> np.ndarray:
        """One score per option from a state vector and the option vectors (n, N_OPT)."""
        return _mlp((self.s_mean, self.s_std, self.o_mean, self.o_std), self.layers, self.ns, s, opts)

    def count_logits(self, s, rows) -> np.ndarray:
        """One score per possible count from a state vector and count_features rows."""
        norms, layers = self.count_net
        return _mlp(norms, layers, self.ns, s, rows)

    def count(self, obs: dict) -> int | None:
        """The pick count the count model prefers at a multi-card pick; None without one."""
        if self.count_net is None:
            return None
        ks = pf.count_range(obs)
        if len(ks) <= 1:
            return ks[0] if ks else None
        z = self.count_logits(pf.state_features(obs), pf.count_features(obs))
        return ks[int(np.argmax(z))]

    def probs(self, obs: dict) -> np.ndarray:
        """P(option | state) over obs['select']['option']."""
        z = self.logits(*pf.features(obs))
        z = np.exp(z - z.max())
        return z / z.sum()

    def ranking(self, obs: dict) -> list[int]:
        """Option indices, most likely first."""
        return [int(i) for i in np.argsort(-self.probs(obs), kind="stable")]


_model: PolicyModel | None = None
_tried = False


def get() -> PolicyModel | None:
    """The shipped policy, or None if policy_weights.npz is missing or doesn't match the
    features, or the card table is missing (its features would be wrong)."""
    global _model, _tried
    if not _tried:
        _tried = True
        try:
            _model = PolicyModel.load() if vf.has_table() else None
        except (OSError, ValueError, KeyError):
            _model = None
    return _model
