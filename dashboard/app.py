"""Private read-only run browser with separate owner annotations."""

import json
import os
import re
import secrets
from collections import Counter, deque
from datetime import UTC, datetime
from threading import Lock
from time import monotonic

from botocore.exceptions import BotoCoreError, ClientError
from flask import Flask, abort, redirect, render_template, request, url_for

from dashboard.experiments import PREFIX, install
from dashboard.health import AUDIT, PASS, signal, summarize, trade
from railway.upload_results import client

VERSIONS = {
    "60139876": "V11.5",
    "60132998": "V11.4",
    "60086775": "V11.3",
    "60076607": "V11.2",
    "60057220": "V11.1",
}
REV = "reviews/v1/"


def create_app(storage=None):
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = 16384
    password = os.environ.get("DASH_PASSWORD", "")
    if len(password) < 6:

        @app.before_request
        def locked():
            return (
                "Trainer Desk is locked. Set DASH_PASSWORD to at least 6 characters in Railway.",
                403,
            )

        return app
    bucket = os.environ["S3_BUCKET"]
    s3 = storage or client()

    failures = deque()
    guard = Lock()
    challenge = "", 401, {"WWW-Authenticate": 'Basic realm="Trainer Desk"'}

    @app.before_request
    def protect():
        a = request.authorization
        if not a:
            return challenge
        # One account, one worker. Bound guesses across all clients and threads.
        with guard:
            now = monotonic()
            while failures and failures[0] <= now - 60:
                failures.popleft()
            if len(failures) >= 5:
                return (
                    "Too many failed attempts. Retry in one minute.",
                    429,
                    {"Retry-After": "60"},
                )
            if (
                a.type != "basic"
                or a.username != "trainer"
                or not secrets.compare_digest(
                    (a.password or "").encode(), password.encode()
                )
            ):
                failures.append(now)
                return challenge
        for name in (request.view_args or {}).values():
            if not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.+-]{0,240}", name):
                abort(404)
        if (
            request.method == "POST"
            and request.headers.get("Origin") != "https://" + request.host
        ):
            abort(403)

    @app.after_request
    def headers(response):
        response.headers.update(
            {
                "Cache-Control": "private, no-store",
                "X-Content-Type-Options": "nosniff",
                "Referrer-Policy": "same-origin",
                "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'; form-action 'self'; base-uri 'none'",
            }
        )
        return response

    @app.errorhandler(ClientError)
    @app.errorhandler(BotoCoreError)
    @app.errorhandler(ValueError)
    def failed(_):
        return "Storage or report unavailable. Check the run and try again.", 502

    def paths(prefix, folders=True):
        opts = {"Delimiter": "/"} if folders else {}
        for page in s3.get_paginator("list_objects_v2").paginate(
            Bucket=bucket, Prefix=prefix, **opts
        ):
            if folders:
                for f in page.get("CommonPrefixes", []):
                    yield f["Prefix"][len(prefix) :].rstrip("/")
            else:
                for obj in page.get("Contents", []):
                    yield obj["Key"]

    def read(key, optional=False):
        try:
            body = s3.get_object(Bucket=bucket, Key=key)["Body"]
        except ClientError as e:
            if e.response["Error"]["Code"] in ("NoSuchKey", "404"):
                if optional:
                    return None
                abort(404)
            raise
        try:
            data = body.read(32000001)
            if len(data) > 32000000:
                abort(413)
            return data.decode()
        finally:
            body.close()

    def page(**ctx):
        return render_template("desk.html", versions=VERSIONS, **ctx)

    # Only scan imports since the first Battery ladder with submission metadata.
    latest = {"expires": 0, "run": AUDIT}

    def latest_run():
        if monotonic() >= latest["expires"]:
            run = AUDIT
            for candidate in sorted(paths("runs/"), reverse=True):
                if candidate < "20261220-021918_b5ef1b8c-07b0-4f":
                    break
                if any(
                    "_kaggle-ladder-" in g for g in paths(f"runs/{candidate}/reports/")
                ) and any(c["n"] for c in cards(candidate)):
                    run = candidate
                    break
            latest.update(run=run, expires=60 + monotonic())
        return latest["run"]

    @app.get("/")
    def home():
        return diagnostics(latest_run())

    @app.get("/games")
    def latest_games():
        run = latest_run()
        reports = cards(run)
        if not reports:
            return redirect(url_for("history"))
        return redirect(url_for("games", run=run, group=reports[0]["group"]))

    @app.get("/runs")
    def history():
        return page(runs=sorted(paths("runs/"), reverse=True))

    @app.get("/run/<run>")
    def report(run):
        base = f"runs/{run}/"
        summary = read(base + "logs/summary.md", True)
        raw = read(base + "logs/metrics.json", True)
        metrics = json.loads(raw) if raw else {}
        groups = [
            g
            for g in paths(base + "reports/")
            if g not in ("strategy", "gemini", "artifacts", "lab")
        ]
        if not raw:
            old = read(base + "logs/runs.jsonl", True)
            if old:
                metrics["matches"] = [
                    json.loads(x) for x in old.splitlines() if x.strip()
                ]
        return page(run=run, summary=summary, metrics=metrics, groups=groups)

    def records(run, sub):
        src = read(f"runs/{run}/logs/kaggle_episodes/{sub}/episodes.jsonl")
        return [json.loads(x) for x in src.splitlines() if x.strip()]

    def cards(run):
        result = []
        for group in paths(f"runs/{run}/reports/"):
            if "_kaggle-ladder-" not in group:
                continue
            sub = group.rsplit("-", 1)[-1]
            if not sub.isdigit():
                continue
            raw = read(f"runs/{run}/reports/{group}/games.json", True)
            if raw is None:
                continue
            report = json.loads(raw)
            if str((report.get("summary") or {}).get("submission")) != sub:
                continue
            stats = summarize(records(run, sub), report["games"])
            result.append(
                {**stats, "group": group, "version": VERSIONS.get(sub, sub), "sub": sub}
            )
        return sorted(result, key=lambda x: int(x["sub"]), reverse=True)

    @app.get("/health/<run>")
    def diagnostics(run):
        reports = cards(run)
        picks = []
        if reports and run != AUDIT:
            group = reports[0]["group"]
            rows, _ = dataset(run, group)
            seen = set()
            for game in sorted(rows, key=lambda g: g["stem"], reverse=True):
                if game["result"] != "lost":
                    continue
                for tag in game.get("tags", {}):
                    if tag not in seen:
                        picks.append((game["stem"], tag, game.get("turns")))
                        seen.add(tag)
                        break
                if len(picks) == 4:
                    break
        return page(
            health=reports,
            picks=picks,
            archive=AUDIT,
            snapshot=run,
            audited=run == AUDIT,
            pass_tag=PASS,
            notice=json.loads(read(PREFIX + "matched.json", True) or "{}").get("state")
            if run == AUDIT
            else None,
        )

    def dataset(run, group):
        report = json.loads(read(f"runs/{run}/reports/{group}/games.json"))
        info = report.get("summary") or {}
        sub = str(info.get("submission", ""))
        rows = report["games"]
        if sub:
            episodes = records(run, sub)
            public = {
                str(r["episode"])
                for r in episodes
                if str(r["type"]).upper().endswith("PUBLIC")
            }
            rows = [g for g in rows if g["stem"].split("_")[0][2:] in public]
        return rows, sub

    @app.get("/run/<run>/<group>")
    def games(run, group):
        rows, sub = dataset(run, group)
        tag = request.args.get("flag", "")
        result = request.args.get("result", "")
        metric = request.args.get("metric", "")
        if metric and sub:
            ids = summarize(records(run, sub), rows)["ids"]
            rows = [g for g in rows if g["stem"].split("_")[0][2:] in ids]
        counts = Counter(g["result"] for g in rows)
        tags = Counter(t for g in rows if g["result"] == "lost" for t in g["tags"])
        opponents = Counter()
        for g in rows:
            seat = g.get("a_seat")
            if seat in (0, 1) and len(g.get("agents") or []) == 2:
                g["opponent"] = str(g["agents"][1 - seat])
                opponents[g["opponent"]] += 1
        vs = request.args.get("vs", "")
        selected = [
            g
            for g in rows
            if (not tag or tag in g["tags"])
            and (not metric or signal(g, metric))
            and (not result or result == g["result"])
            and (not vs or vs == g.get("opponent"))
        ]
        return page(
            run=run,
            group=group,
            rows=selected,
            metric=metric,
            counts=counts,
            tags=tags,
            tag=tag,
            result=result,
            vs=vs,
            opponents=opponents,
            version=VERSIONS.get(sub, sub),
        )

    @app.route("/run/<run>/<group>/<stem>", methods=["GET", "POST"])
    def play(run, group, stem):
        rows, sub = dataset(run, group)
        if not any(g["stem"] == stem for g in rows):
            abort(404)
        raw = read(f"runs/{run}/reports/{group}/games/{stem}.html")
        _, marker, data = raw.partition('id="data">')
        if not marker:
            abort(422)
        game = json.loads(data.split("</script>", 1)[0])
        seat = game["a_seat"]
        steps = game["steps"]
        tag = request.args.get("flag")
        i = request.args.get("i", type=int)
        if i is None:
            i = next((k for k, s in enumerate(steps) if tag in s.get("tags", [])), 0)
        if not 0 <= i < len(steps):
            abort(404)
        audit = {}
        if stem.startswith("ep131215265_"):
            audit = json.loads(
                read(f"review-audits/v116/{run}/{group}/{stem}.json", True) or "{}"
            )
        for index, entry in audit.get("steps", {}).items():
            step = steps[int(index)]
            if (
                step["p"] == seat
                and entry["played"] == step["ch"]
                and len(entry["options"]) == len(step["opts"])
            ):
                step["opts"] = entry["options"]
        focus = audit.get("notes", {}).get(str(i), {})
        anchor = focus.get("start", i)
        s = steps[i]
        key = f"{REV}{run}/{group}/{stem}/{i}.json"
        if request.method == "POST":
            text = request.form.get("note", "").strip()
            pick = request.form.get("pick", "")
            start = (
                request.form.get("start", type=int) if "start" in request.form else i
            )
            if start is None or not 0 <= start <= i or steps[start]["p"] != seat:
                abort(400)
            if (
                seat not in (0, 1)
                or s["p"] != seat
                or not text
                or len(text) > 2000
                or pick
                and pick not in map(str, range(len(s["opts"])))
            ):
                abort(400)
            row = {
                "run": run,
                "group": group,
                "stem": stem,
                "i": i,
                "turn": s["t"],
                "start": start,
                "played": s["ch"],
                "options": s["opts"],
                "preferred": int(pick) if pick else None,
                "note": text,
                "updated": datetime.now(UTC).isoformat(),
            }
            s3.put_object(
                Bucket=bucket,
                Key=key,
                Body=json.dumps(row).encode(),
                ContentType="application/json",
            )
            return redirect(url_for("play", run=run, group=group, stem=stem, i=i), 303)
        note = json.loads(read(key, True) or "{}")
        return page(
            run=run,
            group=group,
            stem=stem,
            sequence=[
                (
                    j,
                    x["t"],
                    " + ".join(x["opts"][k] for k in x["ch"] if 0 <= k < len(x["opts"]))
                    or x["ctx"],
                )
                for j, x in enumerate(steps[: i + 1])
                if x["p"] == seat
            ],
            focus=focus,
            anchor=anchor,
            comparison=audit.get("control", {}).get(str(anchor)),
            candidate=audit.get("steps", {}).get(str(anchor)),
            version=VERSIONS.get(sub, sub),
            our_steps=[
                (k, x["t"])
                for k, x in enumerate(steps)
                if x.get("p") == seat and x.get("ctx") == "MAIN"
            ],
            seat=seat,
            s=s,
            i=i,
            total=len(steps),
            trade=trade(steps, i, seat),
            note=note,
            flags=[(k, x["t"]) for k, x in enumerate(steps) if x.get("tags")],
        )

    @app.get("/reviews")
    @app.get("/feedback.json")
    def reviews():
        notes = sorted(
            (json.loads(read(k)) for k in paths(REV, False) if k.endswith(".json")),
            key=lambda x: x["updated"],
            reverse=True,
        )
        if request.path.endswith(".json"):
            return (
                {"schema": 1, "step_base": 0, "option_base": 0, "reviews": notes},
                200,
                {"Content-Disposition": "attachment; filename=feedback.json"},
            )
        return page(notes=notes)

    app.extensions["battery_jobs"] = install(
        app, s3, bucket, read, paths, page, storage is None
    )

    if storage is None:

        def verify():
            try:
                with app.test_request_context("/"):
                    run = latest_run()
                    report_cards = cards(run)
                    diagnostics(run)
                    if report_cards:
                        group = report_cards[0]["group"]
                        games(run, group)
                        rows, _ = dataset(run, group)
                        if rows:
                            play(run, group, rows[0]["stem"])
                    print(
                        "Desk audit checked",
                        [
                            (
                                c["version"],
                                c["w"],
                                c["l"],
                                c["losses"],
                                c["zero"],
                                c["passes"],
                            )
                            for c in report_cards
                        ],
                        flush=True,
                    )
            except Exception as exc:  # noqa: BLE001 - diagnostic errors must not stop the viewer
                print("Desk audit unavailable", type(exc).__name__, flush=True)

        from threading import Thread

        Thread(target=verify, daemon=True).start()
    return app
