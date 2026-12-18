"""v9: train the deck-specific policy prior P(a | s) for a deck (docs/strategy/v9.md).

One re-runnable command per deck, on Railway (Kaggle token, card data):

  python tools/build_card_table.py && \\
  python tools/train_deck_policy.py --deck agent/deck.csv --kaggle-days 3 --selfplay-per-deck 20 --rounds 2

Data (each step writes logs/policy_data/<name>.jsonl.gz: one decision per line, the
observation without logs, so features can change without collecting again):
  Mode A  --kaggle-days D: the newest D daily playground episode datasets (one zip per day, as
          extract_value_features.py --whole-day), top --top-frac of each day by avg_score.
          A player is "piloting our deck" when their 60 cards hold every --anchors card (default:
          our evolved Pokémon worth 2+ prizes with 2+ copies, from the card table: the deck's main
          attacker line) and share >= --min-overlap cards with --deck (default 0: no two players
          build the same list, so whole-deck matching finds nobody; owner, 2026-12-16);
          our own team (--exclude-team) is skipped, so we never clone v6-v8 back.
          Label: the option they chose. The generic fallback's choice is recomputed for the report.
  Mode B  --replays DIR... or --selfplay-per-deck N: replays of agent/ (--replays all) whose
          decision lines carry the search record (`search`: candidates, mean leaf scores, the default
          move; tools/run_matches.py logs the agent's LAST_SEARCH). Target: a softmax of the
          candidates' means / --temp, zero on unsearched options. Self-play plays agent/ against
          every tuning deck of decks/pool/ (held-out decks never), piloted by agents/search_pilot,
          at SEARCH_BUDGET_SCALE (--scale).
  --data FILE...: reuse decisions saved by an earlier run (fetch_runs.py get <run> logs).
  --rounds R (Mode B, expert iteration): after each training round the new weights are
          installed as agent/policy_weights.npz (in this container only) and the next self-play
          batch searches with them; every round retrains on all data so far.

Training: the listwise MLP of agent/policy_model.py (state rows first in W0), softmax over each
decision's options, cross-entropy against the target, Adam, early stop on the held-out loss.
Split by episode (Mode A) / match (Mode B), --val-frac held out.

Report (reports/artifacts/policy_report.md and .json, next to policy_weights.npz; private links
after upload): on held-out decisions, top-1 and top-3 agreement of the policy with the label,
against the generic fallback's top-1 and the engine's first option, overall, per source and per context.
Single picks (policy_features.learnable) and, in Mode A, multi-card picks
(policy_features.multi_pick: discards, bench and search targets) are learned; a multi-card
pick's target spreads evenly over the options the player picked. Multi-card picks are scored
apart: does the policy's top k (k from the generic fallback's count, as the agent plays) equal
the player's set, against the fallback's own set.
v10 (docs/strategy/v10.md): Mode A also keeps how many cards each multi-card answer took (empty
answers included) as count records, and a second small listwise MLP (`c_*` arrays in the same
weights file, --count-hidden) learns to rank the allowed counts; the report adds count accuracy
against the generic fallback's count, with a third offline gate.
"""

import argparse
import collections
import gzip
import importlib.util
import itertools
import json
import os
import pickle
import random
import shutil
import subprocess
import sys
import time
import zlib
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "agent"))

import importlib

import numpy as np

# v11.2: POLICY_FEATURES=v11_features trains on the v11 encoder with agent/v11_move_model.py's loader
_FEATURES = os.environ.get("POLICY_FEATURES", "policy_features")
pf = importlib.import_module(_FEATURES)
policy_model = importlib.import_module("v11_move_model" if _FEATURES == "v11_features" else "policy_model")

DATA_DIR = ROOT / "logs" / "policy_data"
OUT = ROOT / "reports" / "artifacts"
SRC_KAGGLE, SRC_SELFPLAY = "kaggle", "selfplay"


# ---------- shared ----------

def overlap(a: list[int], b: list[int]) -> int:
    ca, cb = collections.Counter(a), collections.Counter(b)
    return sum(min(n, cb[c]) for c, n in ca.items())


def keep_obs(obs: dict) -> dict:
    """What a decision record keeps: the board and the selection, not logs or the search blob."""
    return {"select": obs["select"], "current": obs["current"]}


def read_deck(path: Path) -> list[int]:
    ids = [int(x) for x in path.read_text().split() if x.strip()]
    if len(ids) != 60:
        raise SystemExit(f"{path} has {len(ids)} cards, expected 60")
    return ids


_agent = None


def base_choice(obs: dict, deck: list[int]) -> int | None:
    """The agent's move without a policy (agent/main.py's generic fallback, the baseline the
    policy must beat); None if it fails."""
    picks = base_picks(obs)
    return int(picks[0]) if picks else None


def base_picks(obs: dict) -> list[int] | None:
    """The generic fallback's whole answer (all its options, for multi-card picks); None if it fails."""
    global _agent
    try:
        if _agent is None:
            spec = importlib.util.spec_from_file_location("v9_agent", ROOT / "agent" / "main.py")
            _agent = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(_agent)
        return [int(i) for i in _agent.fallback(obs)]
    except Exception:  # noqa: BLE001 - a baseline that fails is just missing
        return None


def record(obs, label, target, base, src, ep, weight=1.0) -> dict:
    cur = obs["current"]
    return {"obs": keep_obs(obs), "label": label, "target": target, "base": base, "src": src, "ep": ep, "w": weight,
            "ctx": obs["select"].get("context"), "turn": cur.get("turn")}


def multi_record(obs, picks: list[int], src, ep) -> dict:
    """A multi-card pick: target spread evenly over the picked options; `base` stays -1 (the
    single-pick metrics skip it), the fallback's set is kept as `base_picks`."""
    n = len(obs["select"]["option"])
    r = record(obs, picks[0], [1.0 / len(picks) if i in picks else 0.0 for i in range(n)], None, src, ep)
    r["picks"], r["base_picks"] = sorted(picks), sorted(base_picks(obs) or [])
    return r


def count_record(obs, k: int, src, ep) -> dict:
    """v10: how many cards a multi-card answer took. Its 'options' are the allowed counts
    (policy_features.count_range); label and base are indices into them (base: the fallback's count)."""
    ks = pf.count_range(obs)
    bp = base_picks(obs)
    base = ks.index(len(bp)) if bp is not None and len(bp) in ks else None
    r = record(obs, ks.index(k), None, base, src, ep)
    r["kind"], r["k"] = "count", k
    return r


def row_features(r: dict):
    """(state vector, option or count rows) for a record from its observation."""
    if r.get("kind") == "count":
        return pf.state_features(r["obs"]), pf.count_features(r["obs"])
    return pf.features(r["obs"])


def compact(r: dict) -> dict | None:
    """A record with its features in place of the observation (float32), so hundreds of
    thousands of Mode A decisions fit in memory; None if the features fail."""
    try:
        s, opts = row_features(r)
    except Exception:  # noqa: BLE001 - a malformed record is dropped
        return None
    out = {k: v for k, v in r.items() if k != "obs"}
    out["s"], out["o"] = np.asarray(s, dtype=np.float32), np.asarray(opts, dtype=np.float32)
    return out


def save(rows: list[dict], name: str) -> Path:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if rows and "s" in rows[0]:  # compact records (numpy features): pickled, our own data only
        path = DATA_DIR / f"{name}.pkl.gz"
        with gzip.open(path, "wb") as f:
            pickle.dump(rows, f, protocol=pickle.HIGHEST_PROTOCOL)
        print(f"Saved {len(rows)} decisions to {path.relative_to(ROOT)}", flush=True)
        return path
    path = DATA_DIR / f"{name}.jsonl.gz"
    with gzip.open(path, "wt") as f:
        for r in rows:
            f.write(json.dumps(r, separators=(",", ":")) + "\n")
    print(f"Saved {len(rows)} decisions to {path.relative_to(ROOT)}", flush=True)
    return path


def load(paths: list[Path]) -> list[dict]:
    out = []
    for p in paths:
        if p.name.endswith(".pkl.gz"):
            with gzip.open(p, "rb") as f:
                out += pickle.load(f)  # our own training files
            continue
        with gzip.open(p, "rt") as f:
            out += [json.loads(ln) for ln in f if ln.strip()]
    return out


# ---------- Mode A: Kaggle replays of our deck ----------

def team_names(replay: dict) -> list[str]:
    info = replay.get("info") or {}
    names = info.get("TeamNames") or [(a or {}).get("Name", "") for a in info.get("Agents") or []]
    return [str(n) for n in names]


def auto_anchors(deck: list[int]) -> list[int]:
    """Our evolved Pokémon worth 2+ prizes that the deck plays 2+ copies of (the attacker line);
    a deck of Basic ex (no such line) uses its two 2+-prize Pokémon with most copies, then prizes."""
    tab = pf.vf.table()
    c = collections.Counter(deck)
    big = [cid for cid, n in c.items() if n >= 2 and (row := tab.get(cid)) and row[pf.vf.K_KIND] == 0
           and row[pf.vf.K_PRIZES] >= 2]
    evolved = [cid for cid in big if tab[cid][pf.vf.K_STAGE] >= 1]
    if evolved:
        return sorted(evolved)
    return sorted(sorted(big, key=lambda cid: (-c[cid], -tab[cid][pf.vf.K_PRIZES], cid))[:2])


def pilots(seat_deck: list[int], deck: list[int], anchors: list[int], min_overlap: int) -> bool:
    return all(a in seat_deck for a in anchors) and overlap(seat_deck, deck) >= min_overlap


def kaggle_decisions(replay: dict, deck: list[int], min_overlap: int, exclude: set[str], ep: int,
                     anchors: list[int] = (), keep_frac: float = 1.0) -> tuple[list[dict], dict]:
    """Decision records of every seat in one Kaggle episode that pilots `deck`."""
    from kaggle_env_match import games_from_env
    from kaggle_episodes import AgentState
    info = {"seats": 0, "overlaps": [], "anchor_seats": 0}
    if any(s != "DONE" for s in replay.get("statuses") or []):
        info["skip"] = "not_done"
        return [], info
    steps = [[AgentState(a) for a in s] for s in replay.get("steps") or []]
    if len(steps) < 2:
        return [], info
    decks = [list(steps[1][j].action or []) for j in range(2)]
    names = team_names(replay)
    seats = []
    for j in range(2):
        ov = overlap(decks[j], deck)
        info["overlaps"].append(ov)
        info["anchor_seats"] += bool(anchors) and all(a in decks[j] for a in anchors)
        if pilots(decks[j], deck, list(anchors), min_overlap) and (j >= len(names) or names[j] not in exclude):
            seats.append(j)
    info["seats"] = len(seats)
    rows = []
    if not seats:
        return rows, info
    rng = random.Random(ep)  # --keep-frac: the same decisions on every run
    for g, game in enumerate(games_from_env(SimpleNamespace(steps=steps))):
        for ln in game["lines"]:
            if ln.get("event") != "decision" or ln.get("player") not in seats:
                continue
            obs, choice = ln.get("obs") or {}, ln.get("choice")
            if not isinstance(choice, list) or rng.random() >= keep_frac:
                continue
            n = len((obs.get("select") or {}).get("option") or [])
            if not all(isinstance(i, int) and 0 <= i < n for i in choice) or len(set(choice)) != len(choice):
                continue
            if pf.learnable(obs) and len(choice) == 1:
                rows.append(record(obs, int(choice[0]), None, base_choice(obs, deck), SRC_KAGGLE, ep))
            elif pf.multi_pick(obs):
                if choice:
                    rows.append(multi_record(obs, [int(i) for i in choice], SRC_KAGGLE, ep))
                if len(pf.count_range(obs)) >= 2 and len(choice) in pf.count_range(obs):
                    rows.append(count_record(obs, len(choice), SRC_KAGGLE, ep))
    return rows, info


def kaggle_task(spec: dict) -> dict:
    from extract_value_features import zip_member
    t0 = time.perf_counter()
    try:
        replay = json.loads(zip_member(spec["zip"], spec["file"]))
        rows, info = kaggle_decisions(replay, spec["deck"], spec["min_overlap"], set(spec["exclude"]), spec["ep"],
                                      spec.get("anchors", []), spec.get("keep_frac", 1.0))
        rows = [c for c in map(compact, rows) if c is not None]
        return {"rows": rows, **info, "status": "ok", "s": time.perf_counter() - t0}
    except Exception as e:  # noqa: BLE001 - one bad file is counted, the run goes on
        return {"rows": [], "status": f"error: {type(e).__name__}: {str(e)[:120]}", "overlaps": []}


def mode_a(args, deck: list[int]) -> list[dict]:
    from extract_value_features import INDEX, csv_file, day_zip
    index = sorted(csv_file(INDEX, "manifest.csv"), key=lambda r: r["date"], reverse=True)
    index = [d for d in index if not d["daily_dataset_slug"].endswith("-index")][: args.kaggle_days]
    exclude = [t.strip() for t in args.exclude_team.split(",") if t.strip()]
    anchors = ([int(x) for x in args.anchors.split(",") if x.strip()] if args.anchors != "auto" else auto_anchors(deck))
    print(f"Mode A: seats whose deck holds all of {anchors} and shares >= {args.min_overlap} cards with ours", flush=True)
    rows: list[dict] = []
    hist: collections.Counter = collections.Counter()
    for day in index:
        ref = f"kaggle/{day['daily_dataset_slug']}"
        manifest = sorted(csv_file(ref, "manifest.csv"), key=lambda r: float(r.get("avg_score") or 0), reverse=True)
        top = manifest[: max(1, int(len(manifest) * args.top_frac))]
        try:  # the index lists a day before Kaggle serves it (lessons learned, 2026-12-17): skip it
            z = day_zip(ref)
        except RuntimeError as e:
            print(f"  {day['date']}: skipped ({str(e)[:120]})", flush=True)
            continue
        specs = [{"zip": str(z), "file": f"{r['episode_id']}.json", "ep": int(r["episode_id"]), "deck": deck,
                  "min_overlap": args.min_overlap, "exclude": exclude, "anchors": anchors,
                  "keep_frac": args.keep_frac} for r in top]
        t0, seats, anchored, errors = time.time(), 0, 0, collections.Counter()
        with ProcessPoolExecutor(args.workers or os.cpu_count()) as ex:
            for res in ex.map(kaggle_task, specs, chunksize=4):
                rows += res["rows"]
                seats += res.get("seats", 0)
                anchored += res.get("anchor_seats", 0)
                for ov in res.get("overlaps", []):
                    hist[min(60, ov // 5 * 5)] += 1
                if res["status"] != "ok":
                    errors[res["status"][:60]] += 1
        print(f"  {day['date']}: {len(top)} episodes, {anchored} seats hold the anchors, {seats} kept (not our team), {len(rows)} decisions so far, "
              f"{time.time() - t0:.0f} s; errors {dict(errors) or 0}", flush=True)
        shutil.rmtree(z.parent, ignore_errors=True)
    print("  deck overlap with --deck over all seats (cards in common, by 5s): "
          + ", ".join(f"{k}+: {hist[k]}" for k in sorted(hist)), flush=True)
    return rows


# ---------- Mode B: search-guided distillation ----------

def softmax_target(cands: list[int], means: dict, n: int, temp: float) -> list[float] | None:
    vals = [(int(i), float(means[str(i)])) for i in cands if str(i) in means]
    if len(vals) < 2:
        return None
    top = max(v for _, v in vals)
    w = {i: np.exp((v - top) / temp) for i, v in vals}
    s = sum(w.values())
    t = [0.0] * n
    for i, x in w.items():
        if 0 <= i < n:
            t[i] = float(x / s)
    return t


def replay_decisions(path: Path, temp: float, min_worlds: int) -> list[dict]:
    with gzip.open(path, "rt") as f:
        lines = [json.loads(ln) for ln in f if ln.strip()]
    ep = zlib.crc32(str(path.parent.name + "/" + path.name.split("_g")[0]).encode())
    rows = []
    for ln in lines:
        s = ln.get("search")
        obs = ln.get("obs") or {}
        if ln.get("event") != "decision" or not s or not pf.learnable(obs) or (s.get("worlds") or 0) < min_worlds:
            continue
        n = len(obs["select"]["option"])
        t = softmax_target(s.get("cands") or [], s.get("means") or {}, n, temp)
        if t is None:
            continue
        rows.append(record(obs, int(np.argmax(t)), t, s.get("base", s.get("v6")), SRC_SELFPLAY, ep))
    return rows


def mode_b_replays(dirs: list[Path], temp: float, min_worlds: int) -> list[dict]:
    files = [p for d in dirs for p in sorted(Path(d).rglob("*.jsonl.gz"))]
    rows = []
    for p in files:
        try:
            rows += replay_decisions(p, temp, min_worlds)
        except (OSError, ValueError, EOFError) as e:
            print(f"  skip {p.name}: {type(e).__name__}", flush=True)
    print(f"  Mode B: {len(files)} replay files, {len(rows)} searched decisions", flush=True)
    return rows


def selfplay(args, deck_path: Path) -> list[Path]:
    """agent/ vs every tuning deck in decks/pool/ (search pilot), --replays all; new replay folders.
    Decks run side by side so every CPU is busy: each run_matches call gets min(matches, CPUs)
    workers, and CPUs // that many decks play at once."""
    import tempfile
    from concurrent.futures import ThreadPoolExecutor

    from run_matches import available_cpus
    pool = json.loads((ROOT / "decks/pool/pool.json").read_text())
    tmp = Path(tempfile.mkdtemp(prefix="v9_pool_"))
    env = {**os.environ, "SEARCH_BUDGET_SCALE": str(args.scale)}
    before = set((ROOT / "replays").glob("*")) if (ROOT / "replays").exists() else set()
    folders = []
    for d in pool["decks"]:
        if d.get("held_out"):
            continue
        folder = tmp / Path(d["file"]).stem
        folder.mkdir()
        shutil.copy(ROOT / "agents/search_pilot/main.py", folder / "main.py")
        shutil.copy(ROOT / "agent/search_core.py", folder / "search_core.py")
        shutil.copy(ROOT / "decks/pool" / d["file"], folder / "deck.csv")
        shutil.copy(deck_path, folder / "opp_deck.csv")
        folders.append(folder)
    cpus = args.workers or available_cpus()
    per = max(1, min(args.selfplay_per_deck, cpus))
    parallel = max(1, cpus // per)
    print(f"== SELFPLAY {len(folders)} decks x {args.selfplay_per_deck} matches, {parallel} decks at a time, "
          f"{per} workers each", flush=True)

    def one(folder: Path) -> None:
        r = subprocess.run([sys.executable, str(ROOT / "tools/run_matches.py"), "agent", str(folder), "-n",
                            str(args.selfplay_per_deck), "--workers", str(per), "--replays", "all"],
                           cwd=ROOT, env=env, check=False, capture_output=True, text=True)
        summary = [ln for ln in (r.stdout + r.stderr).splitlines() if "%]" not in ln][-4:]
        print(f"== SELFPLAY agent vs {folder.name} (exit {r.returncode})\n" + "\n".join(summary), flush=True)

    with ThreadPoolExecutor(parallel) as ex:
        list(ex.map(one, folders))
    shutil.rmtree(tmp, ignore_errors=True)
    return sorted(set((ROOT / "replays").glob("*")) - before)


# ---------- features and training ----------

def featurize(rows: list[dict]):
    """Arrays for training: S (decisions, ns), O (options, no), seg (option -> decision), T (option
    targets), plus per-decision label, baseline move, weight, source, context, episode."""
    S, O, seg, T = [], [], [], []
    keep = []
    for r in rows:
        if "s" in r:  # compact record (Mode A): features already computed
            s, opts = r["s"], r["o"]
        else:
            try:
                s, opts = row_features(r)
            except Exception:  # noqa: BLE001, S112 - a malformed record is dropped
                continue
        n = len(opts)
        t = r["target"] if r.get("target") else [float(i == r["label"]) for i in range(n)]
        if len(t) != n or not 0 <= r["label"] < n:
            continue
        d = len(keep)
        S.append(s)
        O.extend(opts)
        seg += [d] * n
        T += t
        keep.append(r)
    meta = {k: np.array([r.get(k) if r.get(k) is not None else -1 for r in keep]) for k in ("label", "base", "ctx", "ep")}
    meta["w"] = np.array([float(r.get("w") or 1.0) for r in keep])
    meta["src"] = np.array([r["src"] for r in keep])
    meta["picks"] = [r.get("picks") for r in keep]
    meta["base_picks"] = [r.get("base_picks") for r in keep]
    return (np.asarray(S, dtype=np.float32), np.asarray(O, dtype=np.float32), np.asarray(seg, dtype=np.int64),
            np.asarray(T, dtype=np.float32), meta)


def val_mask(ep: np.ndarray, frac: float) -> np.ndarray:
    h = (ep.astype(np.uint64) * np.uint64(2654435761)) % np.uint64(2**32)
    return (h.astype(np.float64) / 2**32) < frac


def standardize(x: np.ndarray):
    mean = x.mean(axis=0) if len(x) else np.zeros(x.shape[1])
    std = x.std(axis=0) if len(x) else np.ones(x.shape[1])
    std = np.where(std < 1e-6, 1.0, std)
    return mean.astype(np.float64), std.astype(np.float64)


class Net:
    """The listwise MLP with manual backprop (same forward as agent/policy_model.py)."""

    def __init__(self, sizes: list[int], rng):
        self.W = [rng.normal(0, np.sqrt(2.0 / a), size=(a, b)).astype(np.float64) for a, b in itertools.pairwise(sizes)]
        self.b = [np.zeros(b) for b in sizes[1:]]

    def forward(self, X):
        hs = [X]
        h = X
        for i, (W, b) in enumerate(zip(self.W, self.b, strict=True)):
            h = h @ W + b
            if i < len(self.W) - 1:
                h = np.maximum(h, 0.0)
            hs.append(h)
        return hs

    def grads(self, hs, dz):
        gW, gb = [None] * len(self.W), [None] * len(self.W)
        d = dz[:, None]
        for i in range(len(self.W) - 1, -1, -1):
            gW[i] = hs[i].T @ d
            gb[i] = d.sum(axis=0)
            if i:
                d = (d @ self.W[i].T) * (hs[i] > 0)
        return gW, gb


def seg_softmax(z: np.ndarray, seg: np.ndarray, n_dec: int) -> np.ndarray:
    mx = np.full(n_dec, -np.inf)
    np.maximum.at(mx, seg, z)
    e = np.exp(z - mx[seg])
    s = np.zeros(n_dec)
    np.add.at(s, seg, e)
    return e / s[seg]


def batch_rows(starts, lens, decs):
    """Option rows of decisions `decs`, and each row's position in the batch."""
    ln = lens[decs]
    rows = np.repeat(starts[decs] - np.cumsum(np.r_[0, ln[:-1]]), ln) + np.arange(ln.sum())
    return rows, np.repeat(np.arange(len(decs)), ln)


def loss_and_probs(net, X, seg_local, T, w, n_dec):
    hs = net.forward(X)
    z = hs[-1][:, 0]
    p = seg_softmax(z, seg_local, n_dec)
    loss = -float(np.sum(w[seg_local] * T * np.log(np.clip(p, 1e-12, 1))) / max(w.sum(), 1e-9))
    return hs, p, loss


def train(S, O, seg, T, w, train_dec, val_dec, args, rng, init=None):
    """Adam on the listwise loss with early stopping on the held-out loss. init: (net, norms) of a
    trained model to start from (v11 step 3a: fine-tune a generalist per deck; its norms are kept)."""
    if init is not None:
        s_mean, s_std, o_mean, o_std = init[1]
    else:
        s_mean, s_std = standardize(S[train_dec])
        tr_rows = np.isin(seg, train_dec)
        o_mean, o_std = standardize(O[tr_rows])
    Xs = ((S - s_mean) / s_std).astype(np.float32)  # float32: v11 step 3a trains on many days of decisions
    Xo = ((O - o_mean) / o_std).astype(np.float32)
    n_dec = len(S)
    lens = np.bincount(seg, minlength=n_dec)
    starts = np.r_[0, np.cumsum(lens)[:-1]]
    hidden = [int(h) for h in args.hidden.split(",") if h]
    net = Net([S.shape[1] + O.shape[1], *hidden, 1], rng)
    if init is not None:
        net.W, net.b = [W.copy() for W in init[0].W], [b.copy() for b in init[0].b]
    m = [np.zeros_like(W) for W in net.W] + [np.zeros_like(b) for b in net.b]
    v = [np.zeros_like(x) for x in m]
    step, best, best_state, bad = 0, np.inf, None, 0

    def xb(decs):
        rows, local = batch_rows(starts, lens, decs)
        X = np.hstack([Xs[seg[rows]], Xo[rows]])
        return X, local, T[rows], w[decs]

    Xv = xb(val_dec) if len(val_dec) else None
    for epoch in range(args.epochs):
        order = rng.permutation(train_dec)
        for k in range(0, len(order), args.batch):
            decs = order[k:k + args.batch]
            X, local, Tb, wb = xb(decs)
            hs, p, _ = loss_and_probs(net, X, local, Tb, wb, len(decs))
            dz = wb[local] * (p * np.bincount(local, weights=Tb, minlength=len(decs))[local] - Tb) / wb.sum()
            gW, gb = net.grads(hs, dz)
            params = net.W + net.b
            grads = [g + args.l2 * W for g, W in zip(gW, net.W, strict=True)] + gb
            step += 1
            for i, (P, g) in enumerate(zip(params, grads, strict=True)):
                m[i] = 0.9 * m[i] + 0.1 * g
                v[i] = 0.999 * v[i] + 0.001 * g * g
                P -= args.lr * (m[i] / (1 - 0.9 ** step)) / (np.sqrt(v[i] / (1 - 0.999 ** step)) + 1e-8)
        vl = loss_and_probs(net, Xv[0], Xv[1], Xv[2], Xv[3], len(val_dec))[2] if Xv else 0.0
        print(f"  epoch {epoch + 1}: val loss {vl:.4f}", flush=True)
        if vl < best - 1e-4:
            best, bad = vl, 0
            best_state = ([W.copy() for W in net.W], [b.copy() for b in net.b])
        else:
            bad += 1
            if bad >= args.patience:
                break
    if best_state:
        net.W, net.b = best_state
    return net, (s_mean, s_std, o_mean, o_std)


def export_count(net, norms) -> dict:
    """The count model's arrays, prefixed c_ (policy_model.PolicyModel reads them)."""
    s_mean, s_std, o_mean, o_std = norms
    a = {"c_s_mean": s_mean, "c_s_std": s_std, "c_o_mean": o_mean, "c_o_std": o_std, "cnt_names": np.array(pf.CNT_NAMES)}
    for i, (W, b) in enumerate(zip(net.W, net.b, strict=True)):
        a[f"c_W{i}"], a[f"c_b{i}"] = W, b
    return a


def evaluate_count(model: policy_model.PolicyModel, S, C, seg, meta, decs) -> dict:
    """Count accuracy of the count model and of the generic fallback's count, by group."""
    groups: dict = collections.defaultdict(collections.Counter)
    lens = np.bincount(seg, minlength=len(S))
    starts = np.r_[0, np.cumsum(lens)[:-1]]
    for d in decs:
        z = model.count_logits(S[d], C[starts[d]:starts[d] + lens[d]])
        lab, base, ctx = int(meta["label"][d]), int(meta["base"][d]), int(meta["ctx"][d])
        kind = "take-many (bench, search)" if ctx in TAKE_MANY else "take-few (discards, costs)"
        for g in ("count all", f"count {kind}", f"count ctx {ctx_name(ctx)}"):
            c = groups[g]
            c["n"] += 1
            c["model"] += int(np.argmax(z)) == lab
            c["base"] += base == lab
    return {g: {"n": c["n"], "model": round(c["model"] / c["n"], 4), "fallback": round(c["base"] / c["n"], 4)}
            for g, c in groups.items()}


def fit_count(rows: list[dict], args) -> tuple[dict, dict]:
    """Train the v10 count model on count records; (arrays, held-out results), or ({}, {})."""
    if len(rows) < 50:
        print(f"Count model: only {len(rows)} count records, not trained", flush=True)
        return {}, {}
    S, C, seg, T, meta = featurize(rows)
    vm = val_mask(meta["ep"], args.val_frac)
    train_dec, val_dec = np.flatnonzero(~vm), np.flatnonzero(vm)
    print(f"Count model: training on {len(train_dec)} multi-card answers, {len(val_dec)} held out", flush=True)
    cargs = SimpleNamespace(**{**vars(args), "hidden": args.count_hidden})
    net, norms = train(S, C, seg, T, meta["w"].astype(np.float64), train_dec, val_dec, cargs, np.random.default_rng(args.seed + 1))
    return export_count(net, norms), {"S": S, "C": C, "seg": seg, "meta": meta,
                                      "decs": val_dec if len(val_dec) else train_dec}


def export(net, norms, deck: list[int]) -> dict:
    s_mean, s_std, o_mean, o_std = norms
    a = {"s_mean": s_mean, "s_std": s_std, "o_mean": o_mean, "o_std": o_std,
         "state_names": np.array(pf.state_names()), "opt_names": np.array(pf.OPT_NAMES), "deck": np.array(deck)}
    for i, (W, b) in enumerate(zip(net.W, net.b, strict=True)):
        a[f"W{i}"], a[f"b{i}"] = W, b
    return a


# Decision contexts by name (agent/policy_features.CONTEXTS), and the multi-card picks where the
# generic fallback takes as many as allowed (search_core.TAKE_ALL); every other one takes as few.
CTX_NAMES = {0: "main", 1: "setup Active", 2: "setup Bench", 3: "switch", 4: "promote", 5: "to Bench",
             7: "to hand", 8: "discard", 9: "from discard", 15: "target", 21: "attach target",
             22: "pick from deck", 30: "pay energy", 37: "evolve target", 38: "count", 41: "go first"}
TAKE_MANY = {2, 5, 7, 22}
I_PRIZES, I_POKEMON = pf.OPT_NAMES.index("src_prizes"), pf.OPT_NAMES.index("src_pokemon")


def ctx_name(c) -> str:
    return f"{int(c)} {CTX_NAMES.get(int(c), 'other')}"


def big_mons(opts: np.ndarray) -> np.ndarray:
    """Per option: is the card a Pokémon worth 2+ prizes (a Pokémon ex)? From raw option features."""
    return (opts[:, I_POKEMON] > 0.5) & (opts[:, I_PRIZES] > 0.5)


def evaluate(model: policy_model.PolicyModel, S, O, seg, meta, decs) -> dict:
    """Top-1 / top-3 agreement on decisions `decs`, the fallback's and the first option's top-1, by group."""
    groups: dict = collections.defaultdict(lambda: collections.Counter())
    lens = np.bincount(seg, minlength=len(S))
    starts = np.r_[0, np.cumsum(lens)[:-1]]
    for d in decs:
        z = model.logits(S[d], O[starts[d]:starts[d] + lens[d]])
        rank = list(np.argsort(-z, kind="stable"))
        picks = meta["picks"][d] if "picks" in meta else None
        if picks:  # multi-card pick: exact set agreement, and how many Pokémon ex each side picks
            bp = meta["base_picks"][d] or []
            big = big_mons(O[starts[d]:starts[d] + lens[d]])
            play = rank[:len(bp)] if bp else []
            ctx = int(meta["ctx"][d])
            kind = "take-many (bench, search)" if ctx in TAKE_MANY else "take-few (discards, costs)"
            for g in ("multi all", f"multi {kind}", f"multi ctx {ctx_name(ctx)}"):
                c = groups[g]
                c["n"] += 1
                c["ex_player"] += int(big[picks].sum())
                c["ex_policy"] += int(big[play].sum()) if play else 0
                c["ex_base"] += int(big[bp].sum()) if bp else 0
                c["cards_player"] += len(picks)
                c["cards_policy"] += len(play)
                c["cards_base"] += len(bp)
                c["set_true_k"] += sorted(rank[:len(picks)]) == picks
                c["set_play"] += bool(bp) and sorted(rank[:len(bp)]) == picks
                c["base_set"] += bp == picks
                c["k_same"] += len(bp) == len(picks)
                c["hit"] += len(set(rank[:len(picks)]) & set(picks)) / len(picks)
            continue
        lab, base = int(meta["label"][d]), int(meta["base"][d])
        for g in ("all", f"src {meta['src'][d]}", f"ctx {meta['ctx'][d]}"):
            c = groups[g]
            c["n"] += 1
            c["top1"] += rank[0] == lab
            c["top3"] += lab in rank[:3]
            c["first"] += lab == 0
            if base >= 0:
                c["base_n"] += 1
                c["base"] += base == lab
                c["pol_on_base"] += rank[0] == lab
    out = {}
    for g, c in groups.items():
        n = c["n"]
        if g.startswith("multi"):
            out[g] = {"n": n, **{k: round(c[k] / n, 4) for k in ("set_true_k", "set_play", "base_set", "k_same", "hit")},
                      **{f"ex_{w}": round(c[f"ex_{w}"] / c[f"cards_{w}"], 4) if c[f"cards_{w}"] else None
                         for w in ("player", "policy", "base")}}
            continue
        out[g] = {"n": n, "top1": round(c["top1"] / n, 4), "top3": round(c["top3"] / n, 4), "first": round(c["first"] / n, 4),
                  "base_n": c["base_n"], "base_top1": round(c["base"] / c["base_n"], 4) if c["base_n"] else None,
                  "policy_top1_where_base": round(c["pol_on_base"] / c["base_n"], 4) if c["base_n"] else None}
    return out


def report(res: dict, summary: dict) -> str:
    lines = ["# v9/v10 policy training report", "", "```", json.dumps(summary, indent=1), "```", "",
             ("Held-out decisions. top1/top3: policy agrees with the label; fallback top-1: the generic fallback's move does (on the decisions "
              "where it is known), next to the policy's top-1 on the same decisions; first: the engine's first option."),
             "", "| group | n | policy top-1 | policy top-3 | fallback top-1 (n) | policy top-1 where fallback known | first |",
             "|---|---|---|---|---|---|---|"]
    singles = [g for g in res if not g.startswith(("multi", "count"))]
    counts = [g for g in res if g.startswith("count")]
    multis = [g for g in res if g.startswith("multi")]
    for g in sorted(singles, key=lambda k: (k != "all", not k.startswith("src"), k)):
        r = res[g]
        lines.append(f"| {g} | {r['n']} | {r['top1']} | {r['top3']} | {r['base_top1']} ({r['base_n']}) | "
                     f"{r['policy_top1_where_base']} | {r['first']} |")
    if multis:
        lines += ["", ("Multi-card picks (discards, bench, search targets), exact set agreement with the player. "
                       "policy (true k): the policy's top k with the player's k; policy as played: top k with the "
                       "fallback's k; fallback: the generic fallback's set; same k: the fallback's count matches; "
                       "hit: share of the player's cards in the policy's top k (true k). ex picked: share of the cards "
                       "picked that are Pokémon worth 2+ prizes, by the player / the policy as played / the fallback "
                       "(on discards, lower is better and the player's share is the reference)."),
                  "", "| group | n | policy (true k) | policy as played | fallback | same k | hit | ex picked: player / policy / fallback |",
                  "|---|---|---|---|---|---|---|---|"]
        for g in sorted(multis, key=lambda k: (k != "multi all", not k.startswith("multi take"), k)):
            r = res[g]
            lines.append(f"| {g} | {r['n']} | {r['set_true_k']} | {r['set_play']} | {r['base_set']} | {r['k_same']} | {r['hit']} | "
                         f"{r['ex_player']} / {r['ex_policy']} / {r['ex_base']} |")
    if counts:
        lines += ["", ("v10 pick count, held out: how often the count model / the generic fallback's count rule takes "
                       "as many cards as the player did (empty answers included)."),
                  "", "| group | n | count model | fallback count |", "|---|---|---|---|"]
        for g in sorted(counts, key=lambda k: (k != "count all", not k.startswith("count take"), k)):
            r = res[g]
            lines.append(f"| {g} | {r['n']} | {r['model']} | {r['fallback']} |")
    return "\n".join(lines) + "\n"


def fit(rows: list[dict], args, deck: list[int], tag: str) -> Path:
    t0 = time.time()
    counts = [r for r in rows if r.get("kind") == "count"]
    rows = [r for r in rows if r.get("kind") != "count"]
    S, O, seg, T, meta = featurize(rows)
    if len(S) < 20:
        raise SystemExit(f"only {len(S)} usable decisions: not enough to train")
    vm = val_mask(meta["ep"], args.val_frac)
    train_dec, val_dec = np.flatnonzero(~vm), np.flatnonzero(vm)
    print(f"Training on {len(train_dec)} decisions ({len(O)} options in all), {len(val_dec)} held out; "
          f"featurized in {time.time() - t0:.0f} s", flush=True)
    rng = np.random.default_rng(args.seed)
    w = meta["w"].astype(np.float64)
    net, norms = train(S, O, seg, T, w, train_dec, val_dec, args, rng)
    arrays = export(net, norms, deck)
    count_arrays, cdata = fit_count(counts, args)
    arrays.update(count_arrays)
    model = policy_model.PolicyModel(arrays)  # the shipped forward pass, checked on the same features
    res = evaluate(model, S, O, seg, meta, val_dec if len(val_dec) else train_dec)
    if cdata:
        res.update(evaluate_count(model, cdata["S"], cdata["C"], cdata["seg"], cdata["meta"], cdata["decs"]))
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / "policy_weights.npz"
    np.savez(path, **arrays)
    summary = {"tag": tag, "decisions": len(S), "train": len(train_dec), "val": len(val_dec),
               "sources": dict(collections.Counter(meta["src"].tolist())), "hidden": args.hidden,
               "temp": args.temp, "seconds": round(time.time() - t0)}
    (OUT / "policy_report.json").write_text(json.dumps({"summary": summary, "held_out": res}, indent=1))
    text = report(res, summary)
    (OUT / "policy_report.md").write_text(text)
    print(text, flush=True)
    a = res.get("all", {})
    gate = a.get("base_top1") is not None and a["policy_top1_where_base"] > a["base_top1"]
    print(f"OFFLINE GATE (policy top-1 > generic fallback top-1 on held-out decisions): {'PASS' if gate else 'FAIL'}", flush=True)
    m = res.get("multi all")
    if m:
        ok = m["set_play"] > m["base_set"]
        print(f"OFFLINE GATE multi (policy as played > fallback, exact sets, n={m['n']}): {'PASS' if ok else 'FAIL'} "
              f"({m['set_play']} vs {m['base_set']})", flush=True)
    c = res.get("count all")
    if c:
        print(f"OFFLINE GATE count (count model > fallback count, n={c['n']}): {'PASS' if c['model'] > c['fallback'] else 'FAIL'} "
              f"({c['model']} vs {c['fallback']})", flush=True)
        for g in sorted(k for k in res if k.startswith(("count take", "count ctx 2 ", "count ctx 8 "))):
            print(f"{g}: n={res[g]['n']}, count model {res[g]['model']}, fallback {res[g]['fallback']}", flush=True)
    for g in sorted(k for k in res if k.startswith(("multi take", "multi ctx 8 "))):
        r = res[g]
        print(f"{g}: n={r['n']}, exact set {r['set_play']} (fallback {r['base_set']}), "
              f"Pokémon ex among picks: player {r['ex_player']}, policy {r['ex_policy']}, fallback {r['ex_base']}", flush=True)
    return path


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--deck", type=Path, default=ROOT / "agent" / "deck.csv")
    ap.add_argument("--name", default=time.strftime("v9_%Y%m%d-%H%M%S"))
    ap.add_argument("--data", type=Path, nargs="*", default=[], help="decision files from earlier runs")
    ap.add_argument("--kaggle-days", type=int, default=0, help="Mode A: newest daily datasets to read")
    ap.add_argument("--top-frac", type=float, default=0.5)
    ap.add_argument("--anchors", default="auto", help="card ids a deck must hold to count as ours (comma list, or auto)")
    ap.add_argument("--min-overlap", type=int, default=0, help="cards in common with --deck, on top of the anchors")
    ap.add_argument("--keep-frac", type=float, default=1.0, help="Mode A: share of decisions kept (memory)")
    ap.add_argument("--exclude-team", default="Bridgerunners,Gautam Reddy", help="our team names (never cloned)")
    ap.add_argument("--replays", type=Path, nargs="*", default=[], help="Mode B: replay folders with search records")
    ap.add_argument("--selfplay-per-deck", type=int, default=0, help="Mode B: matches per tuning pool deck")
    ap.add_argument("--rounds", type=int, default=1, help="Mode B self-play rounds (expert iteration)")
    ap.add_argument("--scale", type=float, default=0.3, help="SEARCH_BUDGET_SCALE for self-play")
    ap.add_argument("--temp", type=float, default=100.0, help="Mode B target softmax temperature (leaf points)")
    ap.add_argument("--min-worlds", type=int, default=2)
    ap.add_argument("--kaggle-weight", type=float, default=1.0)
    ap.add_argument("--hidden", default="64,32")
    ap.add_argument("--count-hidden", default="32,16", help="v10 count model's hidden layers")
    ap.add_argument("--epochs", type=int, default=40)
    ap.add_argument("--batch", type=int, default=256)
    ap.add_argument("--lr", type=float, default=1e-3)
    ap.add_argument("--l2", type=float, default=1e-4)
    ap.add_argument("--patience", type=int, default=4)
    ap.add_argument("--val-frac", type=float, default=0.15)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--workers", type=int, default=0)
    ap.add_argument("--install", action="store_true", help="copy the final weights to agent/policy_weights.npz")
    args = ap.parse_args()
    deck = read_deck(args.deck)
    if not pf.vf.has_table():
        raise SystemExit("agent/card_table.json missing: run tools/build_card_table.py first")

    rows = load(args.data) if args.data else []
    if args.data:
        print(f"Loaded {len(rows)} decisions from {len(args.data)} file(s)", flush=True)
    if args.kaggle_days:
        got = mode_a(args, deck)
        for r in got:
            r["w"] = args.kaggle_weight
        save(got, f"{args.name}_modeA")
        rows += got
    if args.replays:
        got = mode_b_replays(args.replays, args.temp, args.min_worlds)
        save(got, f"{args.name}_modeB_replays")
        rows += got
    path = fit(rows, args, deck, "data") if rows else None
    for r in range(args.selfplay_per_deck and args.rounds):
        if path is not None:
            shutil.copy(path, ROOT / "agent" / "policy_weights.npz")  # this round's searches use it
            print(f"Round {r + 1}: self-play with the policy from the last round", flush=True)
        dirs = selfplay(args, args.deck)
        got = mode_b_replays(dirs, args.temp, args.min_worlds)
        save(got, f"{args.name}_modeB_round{r + 1}")
        rows += got
        path = fit(rows, args, deck, f"round {r + 1}")
    if path is None:
        raise SystemExit("no data: give --data, --kaggle-days, --replays or --selfplay-per-deck")
    if args.install:
        shutil.copy(path, ROOT / "agent" / "policy_weights.npz")
        print("Installed agent/policy_weights.npz", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
