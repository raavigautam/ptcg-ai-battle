"""v12: build, push and fetch the private Kaggle notebook that runs one stage (docs/strategy/v12.md 4, 5).

Runs on Railway (Kaggle token), started by the v11 coordinator; the notebook itself runs on Kaggle:

  python tools/build_card_table.py && python tools/v12_notebook.py push --stage 1
  python tools/v12_notebook.py push --stage 2
  python tools/v12_notebook.py fetch --stage 1        # status, then outputs to reports/artifacts/v12/stage1/

build: tars agent/*.py, agent/card_table.json (numbers only) and tools/*.py into notebooks/v12/kernel.py's
BUNDLE, writes CONFIG (stage, commit, the days to attach, the stage's arguments and checks) and a private,
CPU-only, internet-off kernel-metadata.json whose dataset_sources are the daily datasets of those days
(Kaggle mounts them under /kaggle/input: no downloads). Days: --test-day and the --train-days before it,
from the episodes-index manifest (read with the token; --days-json for tests). Stage 1 attaches the test
day only. Output in dist/v12_kernel/<stage>/.
push: build, then `kaggle kernels push`. Returns at once; the notebook runs on Kaggle.
fetch: `kaggle kernels status`, then `kaggle kernels output` into reports/artifacts/v12/stage<N>/ (banked by
the run's upload) and prints stage<N>.json's checks. Never submits anything.
"""

import argparse
import base64
import io
import json
import os
import re
import subprocess
import sys
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

TEMPLATE = ROOT / "notebooks" / "v12" / "kernel.py"
BUILD = ROOT / "dist" / "v12_kernel"
FETCH = ROOT / "reports" / "artifacts" / "v12"
SLUG = "ptcg-v12-stage{stage}"

# Run 20261217-155431_2c144a62-cac6-44's generalist recipe (step 3a, commit 18cec87; its RUN_CMD from the
# coordinator), cut to the generalists: no per-deck models (--train-seats 0 --test-seats 0; pick() shuffles the
# whole list whatever k, so the generalist's seats are the same), the first two sizes in the same order (gen-0
# 256-128-64, gen-1 128-64), no curve or fine-tunes, fewer rate/eval episodes (they don't touch the move models).
STAGE2_ARGS = ["--days", "15", "--half-life", "7", "--episode-half", "pilot", "--gen-seats", "2000",
               "--gen-test-seats", "600", "--gen-hidden", "256,128,64;128,64", "--train-seats", "0",
               "--test-seats", "0", "--stats-episodes", "200", "--eval-episodes", "50"]
# Its log: gen-0 val top-1 0.5506, gen-1 0.5462, both on 324,223 train decisions. Test-day "every" top-1 is
# added (--expect) once the run's opponent_model.json is in.
STAGE2_EXPECT = {"tol": 0.01, "models": {"gen-0": {"val_top1": 0.5506, "train_decisions": 324223},
                                         "gen-1": {"val_top1": 0.5462, "train_decisions": 324223}}}
STAGE1_EXPECT = {"test_seats": 3614}  # runs 3c030d26 and 2c144a62: 3,614 test seats on 2026-12-16


def commit() -> str:
    sha = os.environ.get("RAILWAY_GIT_COMMIT_SHA")
    if sha:
        return sha
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True,
                              check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def bundle() -> str:
    """base64 tar.gz of agent/*.py, agent/card_table.json and tools/*.py (no weights, no data/)."""
    table = ROOT / "agent" / "card_table.json"
    if not table.exists():
        raise SystemExit("agent/card_table.json missing: run tools/build_card_table.py first")
    files = sorted((ROOT / "agent").glob("*.py")) + [table] + sorted((ROOT / "tools").glob("*.py"))
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for f in files:
            tar.add(f, arcname=str(f.relative_to(ROOT)))
    return base64.b64encode(buf.getvalue()).decode()


def index_days() -> list[dict]:
    import extract_value_features as evf
    rows = evf.csv_file(evf.INDEX, "manifest.csv")
    return [{"date": r["date"], "daily_dataset_slug": r["daily_dataset_slug"]} for r in rows
            if not r["daily_dataset_slug"].endswith("-index")]


def pick_days(rows: list[dict], test_day: str, train_days: int) -> list[dict]:
    """The test day and the train_days listed before it, newest first."""
    rows = sorted(rows, key=lambda r: r["date"], reverse=True)
    dates = [r["date"] for r in rows]
    if test_day not in dates:
        raise SystemExit(f"test day {test_day} is not in the index ({dates[:3]}...)")
    i = dates.index(test_day)
    return rows[i:i + 1 + train_days]


def kaggle_user(given: str | None) -> str:
    if given:
        return given
    if os.environ.get("KAGGLE_USERNAME"):
        return os.environ["KAGGLE_USERNAME"]
    try:
        out = subprocess.run(["kaggle", "config", "view"], capture_output=True, text=True, timeout=60, check=False).stdout
        m = re.search(r"username:\s*(\S+)", out)
        if m and m.group(1).lower() != "none":
            return m.group(1)
    except (OSError, subprocess.SubprocessError):
        pass
    raise SystemExit("Kaggle username unknown: pass --user or set KAGGLE_USERNAME")


def config(args, days: list[dict]) -> dict:
    cfg = {"stage": args.stage, "commit": commit(), "days": days, "input": "/kaggle/input", "out": "/kaggle/working/v12"}
    if args.stage == 1:
        cfg.update(day=args.test_day, expect=STAGE1_EXPECT)
    else:
        extra = json.loads(args.expect) if args.expect else {}  # e.g. {"gen-1": {"test_every_top1": 0.55}}
        models = {m: {**w, **extra.get(m, {})} for m, w in STAGE2_EXPECT["models"].items()}
        cfg.update(args=json.loads(args.om_args) if args.om_args else STAGE2_ARGS,
                   expect={**STAGE2_EXPECT, "models": models})
    return cfg


def build(args) -> Path:
    rows = json.loads(Path(args.days_json).read_text()) if args.days_json else index_days()
    days = pick_days(rows, args.test_day, 0 if args.stage == 1 else args.train_days)
    cfg = config(args, days)
    src = TEMPLATE.read_text().replace("__BUNDLE__", bundle()).replace("__CONFIG__", json.dumps(cfg, indent=1))
    user = kaggle_user(args.user)
    slug = SLUG.format(stage=args.stage)
    meta = {"id": f"{user}/{slug}", "title": slug.replace("-", " "), "code_file": "kernel.py", "language": "python",
            "kernel_type": "script", "is_private": True, "enable_gpu": False, "enable_tpu": False,
            "enable_internet": False, "dataset_sources": [f"kaggle/{d['daily_dataset_slug']}" for d in days],
            "competition_sources": [], "kernel_sources": []}
    out = BUILD / f"stage{args.stage}"
    out.mkdir(parents=True, exist_ok=True)
    (out / "kernel.py").write_text(src)
    (out / "kernel-metadata.json").write_text(json.dumps(meta, indent=1))
    print(f"V12 built {out}: {meta['id']}, commit {cfg['commit']}, {len(days)} days "
          f"({days[-1]['date']}..{days[0]['date']}), kernel {len(src) / 1e3:.0f} kB", flush=True)
    return out


def kaggle(*cmd: str, timeout: int = 600) -> str:
    r = subprocess.run(["kaggle", *cmd], capture_output=True, text=True, timeout=timeout, check=False)
    text = (r.stdout + r.stderr).strip()
    print(f"$ kaggle {' '.join(cmd)}\n{text[-2000:]}", flush=True)
    if r.returncode != 0:
        raise SystemExit(f"kaggle {cmd[0]} {cmd[1]} failed ({r.returncode})")
    return text


def fetch(args) -> int:
    kid = f"{kaggle_user(args.user)}/{SLUG.format(stage=args.stage)}"
    status = kaggle("kernels", "status", kid)
    dest = FETCH / f"stage{args.stage}"
    dest.mkdir(parents=True, exist_ok=True)
    kaggle("kernels", "output", kid, "-p", str(dest), timeout=3600)
    found = sorted(dest.rglob(f"stage{args.stage}.json"))
    if not found:
        print(f"V12 FETCH stage {args.stage}: no stage{args.stage}.json yet ({status.splitlines()[-1][:200]})")
        return 1
    res = json.loads(found[0].read_text())
    print(f"V12 FETCH stage {args.stage}: done={res.get('done')} ok={res.get('ok')} seconds={res.get('seconds')} "
          f"commit={res.get('commit')}")
    for k in ("checks", "decisions", "models", "error"):
        if res.get(k) is not None:
            print(f"V12 {k}: {json.dumps(res[k])}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("action", choices=("build", "push", "fetch"))
    ap.add_argument("--stage", type=int, choices=(1, 2), required=True)
    ap.add_argument("--test-day", default="2026-12-16")
    ap.add_argument("--train-days", type=int, default=14)
    ap.add_argument("--om-args", help="stage 2: opponent_model arguments as a JSON list (default: STAGE2_ARGS)")
    ap.add_argument("--expect", help='stage 2: per-model checks merged into STAGE2_EXPECT, e.g. {"gen-1": {"test_every_top1": 0.55}}')
    ap.add_argument("--days-json", help="day list instead of the index (tests)")
    ap.add_argument("--user", help="Kaggle username (default: KAGGLE_USERNAME, then `kaggle config view`)")
    args = ap.parse_args()
    if args.action == "fetch":
        return fetch(args)
    out = build(args)
    if args.action == "push":
        kaggle("kernels", "push", "-p", str(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
