"""Single Railway worker for fixed replay audits. Persist status separately from owner reviews."""

import gzip
import json
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from threading import Lock

from flask import abort, redirect, request

from dashboard.playbook import ACTIONS, LABELS, RUNS, aggregate, inspect_game

PREFIX = "experiments/battery-v1/"


def install(app, s3, bucket, read, paths, page, production):
    executor = ThreadPoolExecutor(max_workers=1)
    lock = Lock()
    active = set()

    def status(name):
        return json.loads(read(PREFIX + name + ".json", True) or "{}")

    def save(name, record):
        record["updated"] = datetime.now(UTC).isoformat(timespec="seconds")
        s3.put_object(
            Bucket=bucket,
            Key=PREFIX + name + ".json",
            Body=json.dumps(record).encode(),
            ContentType="application/json",
        )

    def work(name, record):
        try:
            run, total, _ = RUNS[name]
            base = f"runs/{run}/replays/"
            keys = sorted(k for k in paths(base, False) if k.endswith(".jsonl.gz"))
            if len(keys) != total:
                raise ValueError("Replay count mismatch")
            record.update(state="Running", done=0)
            save(name, record)
            groups = {}
            for k in keys:
                group, file = k[len(base) :].split("/")
                stem = file.removesuffix(".jsonl.gz")
                if not re.fullmatch(
                    r"[0-9-]+_battery-(original|excadrill|search)-vs-agent", group
                ) or not re.fullmatch(r"m\d+_g\d+_aseat[01]", stem):
                    raise ValueError("Unexpected replay key")
                body = s3.get_object(Bucket=bucket, Key=k)["Body"]
                try:
                    with gzip.GzipFile(fileobj=body) as data:
                        game = inspect_game([json.loads(line) for line in data])
                finally:
                    body.close()
                groups.setdefault(group, []).append((stem, game))
                record["done"] += 1
                if record["done"] % 10 == 0:
                    save(name, record)
            results = {g: aggregate(rows) for g, rows in groups.items()}
            record.update(state="Complete", results=results)
            save(name, record)
            print(
                "Battery audit complete",
                name,
                {g: r["counts"] for g, r in results.items()},
                flush=True,
            )
        except Exception as exc:  # noqa: BLE001 - fail closed and keep private replay details out of logs
            record.update(state="Failed", error=type(exc).__name__)
            record.pop("results", None)
            print(
                "Battery audit failed",
                name,
                record["done"],
                record["error"],
                flush=True,
            )
            save(name, record)
        finally:
            with lock:
                active.discard(name)

    def launch(name, initial=False):
        with lock:
            if name in active:
                return
            previous = status(name)
            if initial and previous:
                return
            record = {"state": "Queued", "done": 0}
            save(name, record)
            active.add(name)
            executor.submit(work, name, record)

    @app.route("/experiments", methods=["GET", "POST"])
    def experiments():
        if request.method == "POST":
            name = request.form.get("name", "")
            if name not in RUNS:
                abort(400)
            launch(name)
            return redirect("/experiments", 303)
        jobs = {}
        with lock:
            for name in RUNS:
                row = status(name)
                if row.get("state") in ("Running", "Queued") and name not in active:
                    row["state"] = "Interrupted"
                jobs[name] = row
            busy = bool(active)
        return page(jobs=jobs, plans=RUNS, labels=LABELS, actions=ACTIONS, busy=busy)

    if production:
        from threading import Thread

        Thread(target=launch, args=("matched", True), daemon=True).start()
    return executor
