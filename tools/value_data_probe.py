"""v8 step 1 probe: what training data exists for the value model (docs/strategy/v8.md).

Runs on Railway (needs the Kaggle token, the card data and the bucket keys). Read-only: it
lists, downloads one manifest and one replay into a temporary folder, prints what it finds,
and deletes the folder. Each check runs on its own, so one failure doesn't hide the others.

  python tools/value_data_probe.py                      # every check
  python tools/value_data_probe.py --search "pokemon tcg" --max-datasets 4
  python tools/value_data_probe.py --skip own,bucket       # datasets and cards only

Checks:
  1. Kaggle datasets matching the search terms (do the daily episode datasets exist? owner,
     size, last update), and for the newest few: file count, total size, sample names.
  2. The newest dataset's manifest.csv: columns, rows, rating spread, statuses.
  3. One top-rated replay from it: top-level keys, steps, whether each seat's own observation
     is there (what tools/kaggle_env_match.games_from_env rebuilds), games and decisions.
  4. Our own leaderboard episodes per submission (evals/submissions.md refs).
  5. Replays already in the results bucket: games per run (keys only, nothing downloaded).
  6. The card CSV's column names and row count (for the derived numeric card table).
"""

import argparse
import csv
import io
import json
import os
import shutil
import statistics
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

TIMEOUT = 180
SEARCHES = ["pokemon-tcg-ai-battle-episodes", "ptcg-ai-battle-challenge-playground-episodes",
            "pokemon tcg ai battle episodes"]
SUBMISSIONS = ["59849224", "59860137", "59878555", "59885345", "59888393", "59901904", "59926371"]
CARD_CSV = ROOT / "data" / "EN_Card_Data_R2_full.csv"


def run(*args: str, timeout: int = TIMEOUT) -> str:
    r = subprocess.run(list(args), capture_output=True, text=True, timeout=timeout, check=False)
    if r.returncode != 0:
        raise RuntimeError(f"{' '.join(args[:4])} failed: {(r.stderr or r.stdout).strip()[:400]}")
    return r.stdout


def csv_rows(text: str, first_col: str) -> list[dict]:
    """Parse Kaggle CLI CSV output, skipping warning lines before the header."""
    lines = text.splitlines()
    start = next((i for i, ln in enumerate(lines) if ln.startswith(first_col + ",")), None)
    return [] if start is None else list(csv.DictReader(io.StringIO("\n".join(lines[start:]))))


def section(title: str):
    print(f"\n===== {title}", flush=True)


def check_datasets(searches: list[str], max_datasets: int) -> list[str]:
    section("1. Kaggle datasets")
    refs: dict[str, dict] = {}
    for term in searches:
        try:
            rows = csv_rows(run("kaggle", "datasets", "list", "-s", term, "--sort-by", "updated", "--csv"), "ref")
        except Exception as e:  # noqa: BLE001 (each check is reported and the probe goes on)
            print(f"search {term!r}: {e}")
            continue
        print(f"search {term!r}: {len(rows)} datasets")
        for r in rows:
            refs.setdefault(r["ref"], r)
    ordered = sorted(refs.values(), key=lambda r: r.get("lastUpdated", ""), reverse=True)
    for r in ordered[:40]:
        print(f"  {r['ref']}  size={r.get('size') or r.get('totalBytes')}  updated={r.get('lastUpdated')}")
    episodes = [r["ref"] for r in ordered if "episode" in r["ref"].lower() and not r["ref"].endswith("-index")]
    print(f"{len(episodes)} datasets with 'episode' in the name")
    for ref in episodes[:max_datasets]:
        try:
            files = csv_rows(run("kaggle", "datasets", "files", ref, "--csv", "--page-size", "200"), "name")
        except Exception as e:  # noqa: BLE001 (each check is reported and the probe goes on)
            print(f"  {ref}: files failed: {e}")
            continue
        names = [f["name"] for f in files]
        print(f"  {ref}: {len(files)} files on the first page; sample {names[:3]} ... {names[-2:]}")
        FIRST_FILE[ref] = next((n for n in names if n.endswith(".json")), None)
    return episodes


FIRST_FILE: dict[str, str | None] = {}


def download(ref: str, name: str, dest: Path) -> Path:
    run("kaggle", "datasets", "download", ref, "-f", name, "-p", str(dest), "--force")
    base = Path(name).name
    for p in dest.iterdir():
        if p.name == base:
            return p
        if p.suffix == ".zip" and p.name.startswith(base):
            with zipfile.ZipFile(p) as z:
                z.extractall(dest)
            p.unlink()
            return dest / base
    raise RuntimeError(f"{name} not found after download: {[p.name for p in dest.iterdir()]}")


def check_manifest(ref: str, tmp: Path) -> list[dict]:
    section(f"2. manifest.csv of {ref}")
    path = download(ref, "manifest.csv", tmp)
    with open(path, encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    print(f"{len(rows)} rows; columns: {list(rows[0]) if rows else []}")
    if rows:
        print(f"first row: {rows[0]}")
    for col in rows[0] if rows else []:
        vals = [r[col] for r in rows]
        try:
            nums = [float(v) for v in vals if v not in ("", None)]
        except ValueError:
            counts = {}
            for v in vals:
                counts[v] = counts.get(v, 0) + 1
            if len(counts) <= 12:
                print(f"  {col}: {counts}")
            continue
        if nums:
            q = statistics.quantiles(nums, n=10) if len(nums) > 1 else nums
            print(f"  {col}: min {min(nums):.1f}  deciles {[round(x, 1) for x in q]}  max {max(nums):.1f}")
    return rows


def pick_replay_name(rows: list[dict]) -> str | None:
    cols = list(rows[0]) if rows else []
    rating = next((c for c in cols if "rating" in c.lower() or "score" in c.lower()), None)
    if rating:
        def key(r):
            try:
                return float(r[rating])
            except ValueError:
                return float("-inf")
        rows = sorted(rows, key=key, reverse=True)
    for r in rows:
        for v in r.values():
            if isinstance(v, str) and v.endswith(".json"):
                return v
    for r in rows:  # an id column only: guess the file name
        for c in cols:
            if "episode" in c.lower() and str(r[c]).isdigit():
                return f"{r[c]}.json"
    return None


def check_replay(ref: str, name: str, tmp: Path):
    section(f"3. replay {name} of {ref}")
    path = download(ref, name, tmp)
    print(f"size {path.stat().st_size / 1e6:.1f} MB")
    replay = json.loads(path.read_text())
    print(f"top-level keys: {sorted(replay)}")
    info = replay.get("info") or {}
    print(f"info keys: {sorted(info)}; rewards {replay.get('rewards')}; statuses {replay.get('statuses')}")
    steps = replay.get("steps") or []
    print(f"{len(steps)} steps")
    from kaggle_env_match import games_from_env
    from kaggle_episodes import AgentState
    seen = [0, 0]
    keys = set()
    for step in steps[1:]:
        for j, a in enumerate(step[:2]):
            obs = (a or {}).get("observation") or {}
            if a.get("status") == "ACTIVE" and obs.get("current"):
                seen[j] += 1
                keys |= set(obs["current"])
    print(f"active decisions with a board, per seat: {seen}; current keys: {sorted(keys)}")
    games = games_from_env(SimpleNamespace(steps=[[AgentState(a) for a in s] for s in steps]))
    for g, game in enumerate(games):
        dec = [ln for ln in game["lines"] if ln["event"] == "decision"]
        turns = {(ln["player"], ln["turn"]) for ln in dec}
        print(f"  game {g}: winner {game['winner']}, {len(dec)} decisions, {len(turns)} player-turns")
    one = next((ln["obs"] for game in games for ln in game["lines"] if ln["event"] == "decision"), None)
    if one:
        me = one["current"]["yourIndex"]
        pl = one["current"]["players"]
        print(f"sample board keys, own side: {sorted(pl[me])}; other side: {sorted(pl[1 - me])}")
        mon = next((m for m in (pl[me].get("active") or []) if m), None)
        print(f"sample Pokémon keys: {sorted(mon) if mon else None}")


def check_own_episodes():
    section("4. our leaderboard episodes")
    total = 0
    for sub in SUBMISSIONS:
        try:
            rows = csv_rows(run("kaggle", "competitions", "episodes", sub, "-v"), "id")
            rows = [r for r in rows if str(r.get("id", "")).isdigit()]
        except Exception as e:  # noqa: BLE001 (each check is reported and the probe goes on)
            print(f"  {sub}: {e}")
            continue
        total += len(rows)
        print(f"  {sub}: {len(rows)} episodes")
    print(f"total {total} episodes (best of 3: up to 3 games each)")


def check_bucket():
    section("5. replays in the results bucket")
    bucket = os.environ.get("S3_BUCKET")
    if not bucket:
        print("S3_BUCKET not set; skipped")
        return
    from fetch_runs import client, keys
    s3 = client()
    per_folder: dict[str, int] = {}
    for k in keys(s3, bucket, "runs/"):
        parts = k.split("/")
        if len(parts) >= 5 and parts[2] == "replays" and k.endswith(".jsonl.gz"):
            f = f"{parts[1]}/{parts[3]}"
            per_folder[f] = per_folder.get(f, 0) + 1
    for f, n in sorted(per_folder.items()):
        print(f"  {n:6d}  {f}")
    print(f"total {sum(per_folder.values())} games in {len(per_folder)} replay folders")


def check_cards():
    section("6. card CSV")
    if not CARD_CSV.exists():
        print(f"{CARD_CSV} missing")
        return
    with open(CARD_CSV, encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        n = sum(1 for _ in reader)
        print(f"{n} rows; columns: {reader.fieldnames}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--search", action="append", help="dataset search term (repeatable)")
    ap.add_argument("--max-datasets", type=int, default=4)
    ap.add_argument("--skip", default="", help="comma-separated checks to skip: own,bucket,cards")
    args = ap.parse_args()
    tmp = Path(tempfile.mkdtemp(prefix="value_probe_"))
    try:
        episodes: list[str] = []
        try:
            episodes = check_datasets(args.search or SEARCHES, args.max_datasets)
        except Exception as e:  # noqa: BLE001 (each check is reported and the probe goes on)
            print(f"datasets check failed: {e}")
        if episodes:
            ref = episodes[0]
            name = None
            try:
                name = pick_replay_name(check_manifest(ref, tmp))
            except Exception as e:  # noqa: BLE001 (each check is reported and the probe goes on)
                print(f"manifest check failed: {e}")
            name = name or FIRST_FILE.get(ref)
            try:
                if name:
                    check_replay(ref, name, tmp)
                else:
                    print("no replay file name found")
            except Exception as e:  # noqa: BLE001 (each check is reported and the probe goes on)
                print(f"replay check failed: {e}")
        skip = set(filter(None, args.skip.split(",")))
        for key, fn in (("own", check_own_episodes), ("bucket", check_bucket), ("cards", check_cards)):
            if key in skip:
                continue
            try:
                fn()
            except Exception as e:  # noqa: BLE001 (each check is reported and the probe goes on)
                print(f"{fn.__name__} failed: {e}")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("\nvalue_data_probe done", flush=True)


if __name__ == "__main__":
    main()
