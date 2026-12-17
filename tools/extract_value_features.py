"""v8 step 1: build the value model's training set from replays (docs/strategy/v8.md).

Runs on Railway (Kaggle token, bucket keys, and agent/card_table.json from
tools/build_card_table.py). Streams replays one at a time, never stores them, and writes one
compressed file of features and labels:

  python tools/build_card_table.py && \
  python tools/extract_value_features.py --days 5 --episodes 3000 --bucket-games 1500

Sources:
  kaggle  The newest --days daily playground episode datasets (their -index manifest lists
          them). Per day, the top --top-frac of episodes by avg_score, --episodes split evenly
          over the days. Episodes where a seat didn't end DONE (error, timeout) are skipped.
  bucket  --bucket-games games sampled from the results bucket's replays (runs/*/replays/).
          Many runs kept only player A's losses; a folder whose sampled games are (almost) all
          A losses is dropped at the end, so the labels aren't skewed.

Samples (the state v7 scores: search_core.heuristic at the start of our next turn): for each
game, the first decision of every turn made by that turn's owner, from the owner's own
observation (value_features.extract never reads the opponent's hand). Label 1 if the owner
won the game, 0 if they lost; draws and games under 3 turns are dropped. Each sample also
keeps v7's 6-term score (h7) so step 2 can compare on the same states.

Writes logs/value_data/<name>.npz (X: base features; y, h7, ep, game, player, turn, src, score,
folder), <name>_boards.jsonl.gz (each row's compact board, value_features.compact, so new
features are computed later without downloading replays again: tools/train_value_model.py
--boards) and <name>.json (counts, folders dropped, timings); logs/ is uploaded with the run. A checkpoint
is written every --checkpoint tasks, and --max-minutes stops new work in time.
"""

import argparse
import collections
import csv
import gzip
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zlib
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "agent"))

import numpy as np
import search_core
import value_features as vf

INDEX = "kaggle/the-pokemon-company-ptcg-ai-battle-challenge-playground-episodes-index"
OUT_DIR = ROOT / "logs" / "value_data"
SRC_KAGGLE, SRC_BUCKET = 0, 1
BUCKET_EP_BASE = 1 << 40  # bucket match ids live above Kaggle's episode ids
MIN_TURNS = 3
TIMEOUT = 180


# ---------- sampling (shared by both sources) ----------

def turn_owner(cur: dict) -> int:
    """Turn 1 is the first player's, turn 2 the other player's, and so on (docs/game-rules.md)."""
    first = cur.get("firstPlayer", 0)
    return first if (cur.get("turn") or 0) % 2 == 1 else 1 - first


def samples_from_game(lines: list[dict], winner, anchors=()) -> list[tuple]:
    """(features, label, h7, player, turn, board) for the first owner decision of each turn;
    board is the zlib-compressed JSON of value_features.compact(obs, player), plus both 60-card
    decks from the replay's start line as "decks": [the player's, the opponent's] (the trainer
    clusters real decks into g4's archetypes; features never read them). With anchors (groups of
    card ids), only the seats whose deck holds every id of at least one group (a deck-specific
    model: our deck's states only)."""
    if winner not in (0, 1):
        return []
    out, seen = [], set()
    decks = next((ln.get("decks") for ln in lines if ln.get("event") == "start"), None)
    for ln in lines:
        if ln.get("event") != "decision":
            continue
        obs = ln.get("obs") or {}
        cur = obs.get("current") or {}
        t, p = cur.get("turn") or 0, ln.get("player")
        if t < 1 or (t, p) in seen or p != turn_owner(cur) or cur.get("yourIndex") != p:
            continue
        if not cur.get("players"):
            continue
        if anchors and not (decks and len(decks) == 2 and any(set(g) <= set(decks[p]) for g in anchors)):
            continue
        seen.add((t, p))
        b = vf.compact(obs, p)
        if decks and len(decks) == 2:  # training only (archetype clusters): never a feature input
            b["decks"] = [list(decks[p]), list(decks[1 - p])]
        board = zlib.compress(json.dumps(b, separators=(",", ":")).encode())
        out.append((vf.extract(obs, p), int(winner == p), search_core.heuristic(obs, p), p, t, board))
    turns = {r[4] for r in out}
    return out if len(turns) >= MIN_TURNS else []


def parse_anchors(text: str) -> tuple[tuple[int, ...], ...]:
    """'639,641|1387,1406' -> ((639, 641), (1387, 1406)); '' -> ()."""
    groups = (tuple(int(a) for a in g.split(",") if a.strip()) for g in text.split("|"))
    return tuple(g for g in groups if g)


def anchor_counts(boards_file: Path, anchors) -> dict[str, int]:
    """Samples per anchor group, by the player's logged deck (a sample can count in several)."""
    counts = {",".join(map(str, g)): 0 for g in anchors}
    with gzip.open(boards_file, "rt") as f:
        for line in f:
            decks = json.loads(line).get("decks") or [[]]
            for g in anchors:
                counts[",".join(map(str, g))] += set(g) <= set(decks[0])
    return counts


# ---------- workers ----------

def run(*args: str) -> str:
    r = subprocess.run(list(args), capture_output=True, text=True, timeout=TIMEOUT, check=False)
    if r.returncode != 0:
        raise RuntimeError(f"{' '.join(args[:4])}: {(r.stderr or r.stdout).strip()[:300]}")
    return r.stdout


def kaggle_file(ref: str, name: str, dest: Path, attempts: int = 4) -> Path:
    from value_data_probe import download
    for i in range(attempts):
        try:
            return download(ref, name, dest)
        except (RuntimeError, subprocess.TimeoutExpired):
            if i == attempts - 1:
                raise
            time.sleep(5 * 3 ** i)
    raise AssertionError("unreachable")


# ---------- whole-day downloads (one Kaggle request per day instead of one per episode) ----------
DAY_DIR = Path(tempfile.gettempdir()) / "vf_days"
DAY_WAITS = (60, 120, 300, 600, 900)  # seconds to wait after a 429 before retrying a day
_zips: dict = {}


def day_zip(ref: str, waits=DAY_WAITS) -> Path:
    """Download a whole daily dataset as one zip (kept zipped; replays are read from it one at a
    time). On a failure (429 rate limit, network) waits and retries; raises after the last wait,
    or at once when Kaggle says the dataset is not found."""
    dest = DAY_DIR / ref.rsplit("/", 1)[1]
    shutil.rmtree(dest, ignore_errors=True)
    dest.mkdir(parents=True)
    for i, pause in enumerate((*waits, None)):
        t0 = time.time()
        r = subprocess.run(["kaggle", "datasets", "download", ref, "-p", str(dest)],
                           capture_output=True, text=True, timeout=3 * 3600, check=False)
        zips = sorted(dest.glob("*.zip"))
        if r.returncode == 0 and zips:
            size = zips[0].stat().st_size / 1e9
            print(f"  downloaded {ref} ({size:.1f} GB) in {time.time() - t0:.0f} s", flush=True)
            return zips[0]
        out = (r.stderr or r.stdout).strip()
        msg = out.splitlines()[-1:] or ["no zip"]
        if "not found" in out.lower() or "404" in out:
            # not published yet (the index lists a day before its zip exists): waiting won't help
            raise RuntimeError(f"whole-day download of {ref}: not found ({msg[0][:160]})")
        if pause is None:
            raise RuntimeError(f"whole-day download of {ref} failed: {msg[0][:200]}")
        print(f"  {ref}: {msg[0][:160]}; waiting {pause} s (try {i + 1})", flush=True)
        time.sleep(pause)
    raise AssertionError("unreachable")


def zip_member(zip_path: str, name: str) -> bytes:
    """The bytes of replay `name` (matched by file name, any folder) inside a day's zip."""
    import zipfile
    names = _zips.get(zip_path)
    if names is None:
        with zipfile.ZipFile(zip_path) as z:
            names = _zips[zip_path] = {Path(n).name: n for n in z.namelist()}
    if name not in names:
        raise KeyError(f"{name} not in {Path(zip_path).name}")
    with zipfile.ZipFile(zip_path) as z:
        return z.read(names[name])


def day_batches(specs: list[dict], seed: int) -> list[tuple[str | None, list[dict]]]:
    """Kaggle tasks grouped by day, with the bucket games spread evenly over the days, so a
    time stop still keeps both sources; each batch shuffled."""
    kaggle = [s for s in specs if s["src"] == SRC_KAGGLE]
    bucket = [s for s in specs if s["src"] != SRC_KAGGLE]
    refs = list(dict.fromkeys(s["ref"] for s in kaggle))
    if not refs:
        return [(None, bucket)] if bucket else []
    rng = random.Random(seed)
    out = []
    for i, ref in enumerate(refs):
        batch = [s for s in kaggle if s["ref"] == ref] + bucket[i::len(refs)]
        rng.shuffle(batch)
        out.append((ref, batch))
    return out


_s3 = None


def bucket_get(key: str) -> bytes:
    global _s3
    if _s3 is None:
        from fetch_runs import client
        _s3 = client()
    for i in range(4):
        try:
            return _s3.get_object(Bucket=os.environ["S3_BUCKET"], Key=key)["Body"].read()
        except Exception:
            if i == 3:
                raise
            time.sleep(2 * (i + 1))
    raise AssertionError("unreachable")


def task(spec: dict) -> dict:
    """One episode (Kaggle) or one game file (bucket) -> sample rows. Never raises."""
    t0 = time.perf_counter()
    rows, info = [], {"spec": spec, "games": 0, "status": "ok"}
    try:
        if spec["src"] == SRC_KAGGLE:
            if spec.get("zip"):
                replay = json.loads(zip_member(spec["zip"], spec["file"]))
            else:
                tmp = Path(tempfile.mkdtemp(prefix="vf_"))
                try:
                    replay = json.loads(kaggle_file(spec["ref"], spec["file"], tmp).read_text())
                finally:
                    shutil.rmtree(tmp, ignore_errors=True)
            if any(s != "DONE" for s in replay.get("statuses") or []):
                info["status"] = "not_done"
                return {"rows": rows, **info}
            from kaggle_env_match import games_from_env
            from kaggle_episodes import AgentState
            steps = [[AgentState(a) for a in s] for s in replay.get("steps") or []]
            for g, game in enumerate(games_from_env(SimpleNamespace(steps=steps))):
                got = samples_from_game(game["lines"], game["winner"], spec.get("anchors", ()))
                info["games"] += bool(got)
                rows += [(*r, spec["ep"], g) for r in got]
        else:
            text = gzip.decompress(bucket_get(spec["key"])).decode()
            lines = [json.loads(ln) for ln in text.splitlines() if ln.strip()]
            res = next((ln for ln in lines if ln.get("event") == "result"), {})
            winner, a_seat = res.get("winner"), res.get("a_seat")
            info["a_lost"] = winner in (0, 1) and a_seat in (0, 1) and winner != a_seat
            info["decided"] = winner in (0, 1)
            got = samples_from_game(lines, winner, spec.get("anchors", ()))
            info["games"] = int(bool(got))
            rows = [(*r, spec["ep"], spec["game"]) for r in got]
    except Exception as e:  # noqa: BLE001 - one bad file is counted, the run goes on
        info["status"] = f"error: {type(e).__name__}: {str(e)[:200]}"
    info["seconds"] = round(time.perf_counter() - t0, 2)
    return {"rows": rows, **info}


# ---------- task lists ----------

def csv_file(ref: str, name: str) -> list[dict]:
    tmp = Path(tempfile.mkdtemp(prefix="vf_"))
    try:
        with open(kaggle_file(ref, name, tmp, attempts=6), encoding="utf-8-sig") as f:  # waits up to ~10 min on 429
            return list(csv.DictReader(f))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def kaggle_tasks(days: int, episodes: int, top_frac: float) -> list[dict]:
    index = sorted(csv_file(INDEX, "manifest.csv"), key=lambda r: r["date"], reverse=True)[:days]
    per_day = max(1, episodes // max(1, len(index)))
    specs = []
    for day in index:
        ref = f"kaggle/{day['daily_dataset_slug']}"
        rows = csv_file(ref, "manifest.csv")
        rows.sort(key=lambda r: float(r.get("avg_score") or 0), reverse=True)
        top = rows[: max(1, int(len(rows) * top_frac))][:per_day]
        print(f"  {day['date']}: {len(rows)} episodes, taking {len(top)} "
              f"(avg_score {float(top[-1]['avg_score']):.0f}–{float(top[0]['avg_score']):.0f})", flush=True)
        specs += [{"src": SRC_KAGGLE, "ref": ref, "file": f"{r['episode_id']}.json", "ep": int(r["episode_id"]),
                   "score": float(r["avg_score"]), "folder": ""} for r in top]
    return specs


def bucket_tasks(n: int, seed: int) -> list[dict]:
    from fetch_runs import client, keys
    s3 = client()
    found = [k for k in keys(s3, os.environ["S3_BUCKET"], "runs/") if "/replays/" in k and k.endswith(".jsonl.gz")]
    print(f"  bucket: {len(found)} replay files", flush=True)
    pick = random.Random(seed).sample(found, min(n, len(found)))
    specs = []
    for k in pick:
        folder, name = k.rsplit("/", 1)
        match = name.split("_g")[0]
        g = int(name.split("_g")[1].split("_")[0]) if "_g" in name else 0
        specs.append({"src": SRC_BUCKET, "key": k, "ep": BUCKET_EP_BASE + zlib.crc32(f"{folder}/{match}".encode()),
                      "game": g, "score": 0.0, "folder": folder})
    return specs


# ---------- output ----------

def losses_only(folder_stats: dict) -> set[str]:
    """Folders whose decided games are >= 95% A losses (runs saved with --replays losses)."""
    bad = set()
    for f, (n, lost) in folder_stats.items():
        if n and (lost / n >= 0.95 if n >= 5 else lost == n):
            bad.add(f)
    return bad


def error_kind(status: str) -> str:
    """An error status without episode ids, file names and numbers, so throttling, 404s and
    timeouts count as one kind each."""
    return re.sub(r"\d+", "N", re.sub(r"\S+\.json", "<file>", status))[:120]


def boards_path(npz: Path) -> Path:
    return npz.with_name(npz.stem + "_boards.jsonl.gz")


def save(path: Path, rows: list[tuple], drop: set[str], folders: list[str], summary: dict):
    keep = [r for r in rows if r[-1] not in drop]
    fidx = {f: i for i, f in enumerate(folders)}
    X = np.array([r[0] for r in keep], dtype=np.float32).reshape(-1, vf.N_FEATURES)
    cols = {"y": np.int8, "h7": np.float32, "player": np.int8, "turn": np.int16, "ep": np.int64,
            "game": np.int8, "src": np.int8, "score": np.float32}
    order = ["y", "h7", "player", "turn", "ep", "game", "src", "score"]
    arrays = {c: np.array([r[1 + i] for r in keep], dtype=cols[c]) for i, c in enumerate(order)}
    arrays["folder"] = np.array([fidx.get(r[-1], -1) for r in keep], dtype=np.int32)
    path.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(path, X=X, names=np.array(vf.NAMES), folders=np.array(folders), **arrays)
    with gzip.open(boards_path(path), "wt") as f:  # one compact board per row, same order
        for r in keep:
            f.write(zlib.decompress(r[9]).decode() + "\n")
    summary = {**summary, "samples": len(keep), "dropped_samples": len(rows) - len(keep)}
    path.with_suffix(".json").write_text(json.dumps(summary, indent=1))
    return summary


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--days", type=int, default=5)
    ap.add_argument("--episodes", type=int, default=3000, help="Kaggle episodes in total (0: none)")
    ap.add_argument("--top-frac", type=float, default=0.3)
    ap.add_argument("--bucket-games", type=int, default=1500)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--seed", type=int, default=8)
    ap.add_argument("--max-minutes", type=float, default=80)
    ap.add_argument("--checkpoint", type=int, default=300)
    ap.add_argument("--name", default="v8_train")
    ap.add_argument("--whole-day", action="store_true",
                    help="one Kaggle request per day: download each daily dataset whole, read replays from it")
    ap.add_argument("--anchors", default="",
                    help="comma-separated card ids: keep only seats whose deck holds all of them "
                         "(e.g. 96,756 for a model of our deck's positions); '|' separates groups, a "
                         "seat is kept if its deck holds every id of any group (639,641|1387,1406)")
    ap.add_argument("--kaggle-breaker", type=int, default=25,
                    help="stop Kaggle downloads after this many fail in a row (throttling)")
    args = ap.parse_args()

    if not vf.has_table():
        print("agent/card_table.json missing: run tools/build_card_table.py first", file=sys.stderr)
        return 1
    t_start = time.time()
    print("Listing tasks", flush=True)
    specs = (kaggle_tasks(args.days, args.episodes, args.top_frac) if args.episodes else [])
    specs += bucket_tasks(args.bucket_games, args.seed) if args.bucket_games else []
    anchors = parse_anchors(args.anchors)
    for s in specs:
        s["anchors"] = anchors
    random.Random(args.seed).shuffle(specs)  # mix sources so a time stop keeps both
    folders = sorted({s["folder"] for s in specs if s["folder"]})
    print(f"{len(specs)} tasks ({sum(s['src'] == SRC_KAGGLE for s in specs)} Kaggle episodes, "
          f"{sum(s['src'] == SRC_BUCKET for s in specs)} bucket games), {args.workers} workers", flush=True)

    rows: list[tuple] = []
    stats = {"ok": 0, "not_done": 0, "error": 0, "games": [0, 0], "seconds": []}
    errors: list[str] = []
    kinds: collections.Counter = collections.Counter()  # error messages by kind (file names stripped)
    streak, skipped = 0, 0  # consecutive Kaggle errors; Kaggle tasks dropped once it refuses
    folder_stats: dict[str, list[int]] = {}
    out = OUT_DIR / f"{args.name}.npz"
    deadline = t_start + args.max_minutes * 60
    done = 0

    def feed():
        """Tasks in order; with --whole-day each day's zip is downloaded before its tasks and
        deleted two days later (by then its tasks have finished)."""
        if not args.whole_day:
            yield from specs
            return
        kept: list[Path] = []
        for ref, batch in day_batches(specs, args.seed):
            if ref is not None:
                if time.time() >= deadline:
                    return
                try:
                    zp = day_zip(ref)
                except (RuntimeError, subprocess.TimeoutExpired) as e:
                    print(f"  skipping {ref}: {e}", flush=True)
                    batch = [b for b in batch if b["src"] != SRC_KAGGLE]
                else:
                    kept.append(zp)
                    for b in batch:
                        if b["src"] == SRC_KAGGLE:
                            b["zip"] = str(zp)
                    while len(kept) > 2:
                        shutil.rmtree(kept.pop(0).parent, ignore_errors=True)
            yield from batch

    todo = feed()

    def summary():
        return {"tasks": len(specs), "done": done, **{k: v for k, v in stats.items() if k != "seconds"},
                "task_s_mean": round(sum(stats["seconds"]) / max(1, len(stats["seconds"])), 2),
                "minutes": round((time.time() - t_start) / 60, 1), "args": vars(args),
                "folders_dropped": sorted(losses_only(folder_stats)), "first_errors": errors[:10],
                "error_kinds": kinds.most_common(10), "kaggle_skipped": skipped,
                "features": vf.NAMES}

    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        running = set()
        while True:
            while len(running) < args.workers * 2 and time.time() < deadline:
                spec = next(todo, None)
                if spec is None:
                    break
                if spec["src"] == SRC_KAGGLE and streak >= args.kaggle_breaker:
                    skipped += 1  # Kaggle is refusing downloads: keep the bucket games going,
                    if skipped % 100:  # and try one Kaggle episode in 100 in case it recovers
                        continue
                running.add(pool.submit(task, spec))
            if not running:
                break
            finished, running = wait(running, return_when=FIRST_COMPLETED)
            for fut in finished:
                r = fut.result()
                done += 1
                spec = r["spec"]
                st = r["status"]
                key = "ok" if st == "ok" else "not_done" if st == "not_done" else "error"
                stats[key] += 1
                if key == "error":
                    errors.append(f"{spec.get('file') or spec.get('key')}: {st}")
                    kinds[error_kind(st)] += 1
                if spec["src"] == SRC_KAGGLE:
                    streak = streak + 1 if key == "error" else 0
                    if streak == args.kaggle_breaker:
                        print(f"{streak} Kaggle downloads failed in a row ({kinds.most_common(1)}): "
                              "skipping the remaining Kaggle episodes", flush=True)
                stats["games"][spec["src"]] += r["games"]
                stats["seconds"].append(r.get("seconds", 0))
                if spec["src"] == SRC_BUCKET and r.get("decided"):
                    fs = folder_stats.setdefault(spec["folder"], [0, 0])
                    fs[0] += 1
                    fs[1] += int(r.get("a_lost"))
                rows += [(np.asarray(x, dtype=np.float32), y, h, p, t, ep, g, spec["src"], spec["score"], bz,
                          spec["folder"]) for x, y, h, p, t, bz, ep, g in r["rows"]]
                if done % 100 == 0:
                    print(f"[{done}/{len(specs)}] samples {len(rows)} ok {stats['ok']} not_done {stats['not_done']} "
                          f"errors {stats['error']} {round((time.time() - t_start) / 60, 1)} min", flush=True)
                    if kinds:
                        print(f"  error kinds: {kinds.most_common(3)}", flush=True)
                if done % args.checkpoint == 0:
                    save(out, rows, losses_only(folder_stats), folders, summary())
    if done < len(specs):
        print(f"Stopped at --max-minutes: {done} of {len(specs)} tasks", flush=True)
    s = save(out, rows, losses_only(folder_stats), folders, summary())
    data = np.load(out)
    y, src = data["y"], data["src"]
    for name, code in (("kaggle", SRC_KAGGLE), ("bucket", SRC_BUCKET)):
        m = src == code
        print(f"{name}: {int(m.sum())} samples, {s['games'][code]} games, win label rate {y[m].mean() if m.any() else 0:.3f}")
    print(f"Wrote {out.relative_to(ROOT)} ({out.stat().st_size / 1e6:.1f} MB): {s['samples']} samples, "
          f"{len(set(data['ep'].tolist()))} episodes/matches; dropped {s['dropped_samples']} samples from "
          f"{len(s['folders_dropped'])} losses-only folders; {s['error']} errors, {s['not_done']} not DONE; "
          f"{s['minutes']} min", flush=True)
    if len(anchors) > 1:
        print(f"Samples per anchor group: {anchor_counts(boards_path(out), anchors)}", flush=True)
    for e in errors[:5]:
        print(f"  error: {e}")
    for k, n in kinds.most_common(5):
        print(f"  error kind ({n}): {k}")
    if skipped:
        print(f"  {skipped} Kaggle episodes skipped after {args.kaggle_breaker} failures in a row")
    return 0 if s["samples"] else 1


if __name__ == "__main__":
    sys.exit(main())
