"""v11.2: train the v11 value model (agent/v11_value.py) on top players' leaderboard games.

    python tools/train_v11_value.py <replay folder> [...] [--anchor 849 --anchor-weight 3]

Input: replays rebuilt from Kaggle's daily datasets by tools/daily_turns.py (leaderboard data only). One sample per
turn: the turn owner's first decision, from that player's side (their own hand is in the observation). Labels:
did that player win the game; prizes each side took from this turn's start to the start of the turn two later
(or the game's end). Seats whose deck holds --anchor (our main attacker) get --anchor-weight. Split by episode
(file name e<episode>_g<game>), --val-frac held out for early stopping only.

Writes reports/artifacts/v11_value.npz (copy to agent/). Needs agent/card_table.json and the chain tables the
agent will ship (the encoder reads the chain's gust set and wall table).
"""

import argparse
import gzip
import itertools
import json
import re
import sys
import time
import zlib
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "agent"))
sys.path.insert(0, str(ROOT / "tools"))

import numpy as np

OUT = ROOT / "reports" / "artifacts" / "v11_value.npz"
EP = re.compile(r"e(\d+)_g\d+")


def game_samples(path: str, anchor: int, anchor_weight: float) -> list[tuple]:
    """(features, won, my prizes taken, their prizes taken, weight, episode) per turn of one game."""
    import v11_features as F
    with gzip.open(path, "rt") as fh:
        lines = [json.loads(x) for x in fh if x.strip()]
    res = next((ln for ln in lines if ln.get("event") == "result"), None)
    start = next((ln for ln in lines if ln.get("event") == "start"), None)
    if not res or res.get("winner") not in (0, 1) or not start:
        return []
    winner, decks = res["winner"], start.get("decks") or [[], []]
    m = EP.search(Path(path).name)
    ep = int(m.group(1)) if m else zlib.crc32(path.encode())
    firsts: dict = {}
    for ln in lines:
        if ln.get("event") != "decision":
            continue
        obs = ln.get("obs") or {}
        cur = obs.get("current") or {}
        t = cur.get("turn")
        if t is None or t < 1 or t in firsts or not cur.get("players"):
            continue
        firsts[t] = (ln["player"], obs)
    final = next((ln for ln in lines if ln.get("event") == "final"), None)

    def left(obs, p):
        return len(((obs.get("current") or {}).get("players") or [{}, {}])[p].get("prize") or [])

    out = []
    turns = sorted(firsts)
    for t in turns:
        p, obs = firsts[t]
        later = firsts.get(t + 2, (None, (final or {}).get("obs")))[1]
        if not later or not (later.get("current") or {}).get("players"):
            continue
        try:
            x = F.state_features(obs, p)
        except Exception:  # noqa: BLE001, S112 - a position the encoder cannot read is skipped
            continue
        mine, theirs = left(obs, p) - left(later, p), left(obs, 1 - p) - left(later, 1 - p)
        w = anchor_weight if anchor in (decks[p] if p < len(decks) else []) else 1.0
        out.append((x, float(winner == p), max(0, mine) / 3, max(0, theirs) / 3, w, ep))
    return out


class Net:
    def __init__(self, sizes: list[int], rng):
        self.W = [rng.normal(0, np.sqrt(2.0 / a), (a, b)) for a, b in itertools.pairwise(sizes)]
        self.b = [np.zeros(b) for b in sizes[1:]]
        h = sizes[-1]
        self.Ww, self.bw = rng.normal(0, np.sqrt(1.0 / h), (h, 1)), np.zeros(1)
        self.Wp, self.bp = rng.normal(0, np.sqrt(1.0 / h), (h, 2)), np.zeros(2)

    def params(self):
        return self.W + self.b + [self.Ww, self.bw, self.Wp, self.bp]

    def forward(self, X):
        hs = [X]
        for W, b in zip(self.W, self.b):
            hs.append(np.maximum(hs[-1] @ W + b, 0.0))
        h = hs[-1]
        return hs, (h @ self.Ww + self.bw)[:, 0], h @ self.Wp + self.bp

    def loss_grads(self, X, yw, yp, w, pz_weight):
        hs, z, pz = self.forward(X)
        p = 1.0 / (1.0 + np.exp(-np.clip(z, -30, 30)))
        n = w.sum()
        bce = -(w * (yw * np.log(p + 1e-9) + (1 - yw) * np.log(1 - p + 1e-9))).sum() / n
        mse = (w[:, None] * (pz - yp) ** 2).sum() / n
        dz = (w * (p - yw) / n)[:, None]
        dpz = pz_weight * 2 * w[:, None] * (pz - yp) / n
        h = hs[-1]
        gWw, gbw = h.T @ dz, dz.sum(0)
        gWp, gbp = h.T @ dpz, dpz.sum(0)
        dh = dz @ self.Ww.T + dpz @ self.Wp.T
        gW, gb = [None] * len(self.W), [None] * len(self.W)
        for i in range(len(self.W) - 1, -1, -1):
            dh = dh * (hs[i + 1] > 0)
            gW[i], gb[i] = hs[i].T @ dh, dh.sum(0)
            dh = dh @ self.W[i].T
        return bce + pz_weight * mse, bce, gW + gb + [gWw, gbw, gWp, gbp]


def train(X, yw, yp, w, val, hidden, epochs, lr, pz_weight, seed=11):
    rng = np.random.default_rng(seed)
    net = Net([X.shape[1], *hidden], rng)
    params = net.params()
    m = [np.zeros_like(q) for q in params]
    v = [np.zeros_like(q) for q in params]
    tr = np.where(~val)[0]
    best, best_state, bad, step = 1e9, None, 0, 0
    for ep in range(epochs):
        rng.shuffle(tr)
        for i in range(0, len(tr), 512):
            idx = tr[i:i + 512]
            _, _, g = net.loss_grads(X[idx], yw[idx], yp[idx], w[idx], pz_weight)
            step += 1
            for q, gq, mq, vq in zip(params, g, m, v):
                gq = gq + 1e-5 * q
                mq *= 0.9
                mq += 0.1 * gq
                vq *= 0.999
                vq += 0.001 * gq * gq
                q -= lr * (mq / (1 - 0.9 ** step)) / (np.sqrt(vq / (1 - 0.999 ** step)) + 1e-8)
        vi = np.where(val)[0]
        vl = net.loss_grads(X[vi], yw[vi], yp[vi], w[vi], pz_weight)[1] if len(vi) else 0.0
        print(f"epoch {ep + 1}: val win log loss {vl:.4f}", flush=True)
        if vl < best - 1e-4:
            best, best_state, bad = vl, [q.copy() for q in params], 0
        else:
            bad += 1
            if bad >= 3:
                break
    if best_state is not None:
        for q, s in zip(params, best_state):
            q[...] = s
    return net


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folders", nargs="+")
    ap.add_argument("--anchor", type=int, default=849)
    ap.add_argument("--anchor-weight", type=float, default=3.0)
    ap.add_argument("--hidden", default="256,128,64")
    ap.add_argument("--epochs", type=int, default=30)
    ap.add_argument("--lr", type=float, default=1e-3)
    ap.add_argument("--pz-weight", type=float, default=0.5)
    ap.add_argument("--val-frac", type=float, default=0.1)
    ap.add_argument("--workers", type=int, default=0)
    ap.add_argument("--out", default=str(OUT))
    args = ap.parse_args()
    import v11_features as F
    from run_matches import available_cpus
    files = sorted(str(p) for f in args.folders for p in Path(f).rglob("*.jsonl.gz"))
    t0 = time.time()
    rows = []
    with ProcessPoolExecutor(args.workers or available_cpus()) as ex:
        for got in ex.map(game_samples, files, [args.anchor] * len(files), [args.anchor_weight] * len(files),
                          chunksize=16):
            rows += got
    if not rows:
        print("no samples")
        return 1
    X = np.asarray([r[0] for r in rows], dtype=np.float64)
    yw = np.asarray([r[1] for r in rows])
    yp = np.asarray([[r[2], r[3]] for r in rows])
    w = np.asarray([r[4] for r in rows])
    eps = np.asarray([r[5] for r in rows])
    val = (np.asarray([zlib.crc32(str(e).encode()) for e in eps]) % 1000) < args.val_frac * 1000
    print(f"{len(files)} games, {len(rows)} positions ({int((w > 1).sum())} of our deck), "
          f"{X.shape[1]} features, {time.time() - t0:.0f}s", flush=True)
    mean, std = X[~val].mean(0), np.maximum(X[~val].std(0), 0.05)  # features are ~0-1: no blow-up on a rare one
    net = train((X - mean) / std, yw, yp, w, val, [int(h) for h in args.hidden.split(",") if h], args.epochs,
                args.lr, args.pz_weight)
    arrays = {"s_mean": mean, "s_std": std, "state_names": np.array(F.state_names()),
              "Wwin": net.Ww, "bwin": net.bw, "Wpz": net.Wp, "bpz": net.bp}
    for i, (W, b) in enumerate(zip(net.W, net.b)):
        arrays[f"W{i}"], arrays[f"b{i}"] = W, b
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    np.savez(args.out, **arrays)
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
