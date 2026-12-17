"""v12 stages 1-2 inside the Kaggle notebook (docs/strategy/v12.md section 5), with step 3a's own code.

The notebook (notebooks/v12/kernel.py, built by tools/v12_notebook.py) unpacks the repo at a pinned
commit and runs `python tools/v12_stage.py <config.json>`. Config: {"stage", "commit", "days" (newest
first, {"date", "daily_dataset_slug"}), "input" (mount root), "out" (output folder), plus per stage:}

- stage 1 {"day", "expect": {"test_seats": N}}: scan one day (opponent_model.scan_task), then every
  seat not ours through opponent_model.work_task (decision_rows -> float16 shards). Writes stage1.json:
  manifest episodes, scanned / skipped, seats, decisions by kind (single picks, multi-card picks, count
  records, picks with 2+ options), seconds and CPUs. Check: seats match step 3a's count for that day.
- stage 2 {"args": [...opponent_model arguments...], "expect": {"tol", "models": {name: {"val_top1",
  "train_decisions", "test_every_top1"}}}}: runs opponent_model.main with those arguments (the generalist recipe of
  run 2c144a62) and writes stage2.json: each move model's val top-1, train decisions and test-day top-1
  on every decision, and the same-result check against `expect`.

stage<N>.json is rewritten after each pass (a timed-out session keeps what's done); `ok` is true only if
every check passed. Numbers and card ids only.
"""

import collections
import json
import os
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "agent"))

import v12_kaggle_input  # patches extract_value_features before opponent_model uses it


def cpus() -> int:
    try:
        return len(os.sched_getaffinity(0))
    except AttributeError:
        return os.cpu_count() or 1


class Status:
    """stage<N>.json, rewritten whenever it changes."""

    def __init__(self, out: Path, cfg: dict):
        self.path = out / f"stage{cfg['stage']}.json"
        out.mkdir(parents=True, exist_ok=True)
        self.t0 = time.time()
        self.data = {"stage": cfg["stage"], "commit": cfg.get("commit"), "cpus": cpus(), "done": False, "ok": None}

    def update(self, **kv) -> None:
        self.data.update(kv, seconds=round(time.time() - self.t0))
        self.path.write_text(json.dumps(self.data, indent=1, default=str))
        print(f"V12 {json.dumps({k: v for k, v in kv.items() if k != 'passes'}, default=str)[:600]}", flush=True)


def shard_counts(files: list[str]) -> dict:
    import numpy as np
    c = collections.Counter()
    for f in files:
        with np.load(f) as z:
            if "label" in z.files:
                n = z["n"]
                c["picks"] += len(n)
                c["picks_2plus"] += int((n >= 2).sum())
                c["multi"] += int(z["multi"].sum())
                c["options"] += int(n.sum())
            if "c_label" in z.files:
                c["count_records"] += len(z["c_label"])
    return dict(c)


def stage1(cfg: dict, st: Status) -> bool:
    import opponent_model as om
    from meta_report import main_attacker
    day = next(d for d in cfg["days"] if d["date"] == cfg["day"])
    ref = f"kaggle/{day['daily_dataset_slug']}"
    import extract_value_features as evf
    manifest = evf.csv_file(ref, "manifest.csv")
    folder = evf.day_zip(ref)
    st.update(day=cfg["day"], manifest_episodes=len(manifest), folder=str(folder))
    workers = cfg.get("workers") or cpus()
    specs = [{"day": cfg["day"], "zip": str(folder), "file": f"{r['episode_id']}.json", "ep": int(r["episode_id"])}
             for r in manifest]
    episodes, skip = [], collections.Counter()
    for res in om.run_pool(om.scan_task, specs, workers):
        if "seats" in res:
            episodes.append(res)
        else:
            skip[str(res.get("skip") or res.get("error"))] += 1
    seats = [s for e in episodes for s in e["seats"]]
    ours = sum(s["team"] in om.OUR_TEAMS for s in seats)
    st.update(scanned=len(episodes), scan_skipped=dict(skip), seats=len(seats), our_seats=ours,
              scan_s=round(time.time() - st.t0))
    shutil.rmtree(om.shard_dir(), ignore_errors=True)
    wspecs = [{"zip": e["zip"], "file": e["file"], "ep": e["ep"], "split": "test",
               "rows": [(s["seat"], s["team"], main_attacker(s["deck"]), ["all"], 1.0) for s in e["seats"]
                        if s["team"] not in om.OUR_TEAMS]} for e in episodes]
    status, files = collections.Counter(), []
    for i, res in enumerate(om.run_pool(om.work_task, wspecs, workers), 1):
        status[res["status"][:60]] += 1
        files += [p for p, _ in (res.get("shards") or {}).values()]
        if i % 300 == 0:
            st.update(passes={"rows_done": i, "of": len(wspecs)})
    counts = shard_counts(files)
    want = (cfg.get("expect") or {}).get("test_seats")
    checks = {"seats": {"got": len(seats), "want": want, "ok": want is None or len(seats) == want},
              "row_errors": {"got": sum(n for s, n in status.items() if s != "ok"), "ok": status.get("ok", 0) > 0}}
    st.update(row_status=dict(status), decisions=counts, checks=checks, done=True,
              ok=all(c["ok"] for c in checks.values()))
    return st.data["ok"]


def stage2(cfg: dict, st: Status, out: Path) -> bool:
    import opponent_model as om
    art = out / "artifacts"
    om.OUT = art
    om.DATA_DIR = Path(cfg.get("work") or "/tmp/v12_work") / "opponent_data"

    def checkpoint():  # opponent_model calls it after each pass: bank the report so far
        rep = art / "opponent_model.json"
        if rep.exists():
            st.update(passes={"report": json.loads(rep.read_text()).get("summary")})

    om.checkpoint = checkpoint
    sys.argv = ["opponent_model.py", *cfg["args"]]
    st.update(args=cfg["args"])
    rc = om.main()
    res = json.loads((art / "opponent_model.json").read_text())
    models = {}
    for m in res.get("move_models") or []:
        every = (((m.get("tests") or {}).get("all") or {}).get("all") or {}).get("every") or {}
        models[m["name"]] = {k: m.get(k) for k in ("hidden", "params", "train_decisions", "val_top1", "train_s")}
        models[m["name"]]["test_every_top1"], models[m["name"]]["test_every_n"] = every.get("top1"), every.get("n")
    exp = cfg.get("expect") or {}
    tol = exp.get("tol", 0.01)
    wants = exp.get("models") or ({exp["model"]: exp} if exp.get("model") else {})
    checks = {}
    for name, w in wants.items():
        got = models.get(name, {})
        for k in ("val_top1", "test_every_top1"):
            if w.get(k) is not None:
                checks[f"{name} {k}"] = {"got": got.get(k), "want": w[k],
                                         "ok": got.get(k) is not None and abs(got[k] - w[k]) <= tol}
        if w.get("train_decisions") is not None:
            checks[f"{name} train_decisions"] = {"got": got.get("train_decisions"), "want": w["train_decisions"],
                                                 "ok": got.get("train_decisions") == w["train_decisions"]}
        if not got:
            checks[f"{name} trained"] = {"got": None, "ok": False}
    st.update(summary=res.get("summary"), models=models, checks=checks, rc=rc, done=True,
              ok=rc == 0 and bool(wants) and all(c["ok"] for c in checks.values()))
    return st.data["ok"]


def main() -> int:
    cfg = json.loads(Path(sys.argv[1]).read_text())
    out = Path(cfg.get("out") or "/kaggle/working/v12")
    mounted = v12_kaggle_input.install(cfg["days"], cfg.get("input") or "/kaggle/input")
    st = Status(out, cfg)
    st.update(days_mounted=len(mounted), days_wanted=len(cfg["days"]),
              missing=[d["date"] for d in cfg["days"] if d["daily_dataset_slug"] not in mounted])
    try:
        ok = stage1(cfg, st) if cfg["stage"] == 1 else stage2(cfg, st, out)
    except Exception as e:  # recorded in stage<N>.json, then re-raised
        st.update(error=f"{type(e).__name__}: {str(e)[:300]}", ok=False)
        raise
    print(f"V12 STAGE {cfg['stage']} {'PASS' if ok else 'FAIL'}", flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
