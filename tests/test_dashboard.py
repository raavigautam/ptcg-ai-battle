import json
import sys
from io import BytesIO
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from botocore.exceptions import ClientError

from dashboard.app import create_app

RUN = "20261219-081530_abc"
BASE = f"runs/{RUN}/"
URL = f"/run/{RUN}/sample/ep1_g0"
AUTH = ("trainer", "test-only-password-000000000")
ORIGIN = {"Origin": "https://localhost"}


class Bucket:
    def __init__(self):
        side = {
            "active": {"n": "Heatran", "hp": 140, "e": "MMM"},
            "bench": [],
            "prizes": 5,
            "handCards": ["hidden"],
        }
        step = {
            "t": 2,
            "p": 0,
            "ctx": "MAIN",
            "b": [{**side, "handCards": ["Switch"]}, side],
            "opts": ["Attack", "Pass"],
            "ch": [1],
            "tags": ["Attack available"],
        }
        replay = {"a_seat": 0, "steps": [{**step, "tags": [], "p": 1}, step]}
        game = {
            "stem": "ep1_g0",
            "tags": {"Attack available": 1},
            "a_seat": 0,
            "result": "lost",
            "agents": ["agent", "first"],
            "turns": 5,
            "mistakes": 1,
        }
        self.files = {
            BASE + "logs/summary.md": "Synthetic report",
            BASE + "logs/metrics.json": json.dumps(
                {
                    "matches": [
                        {
                            "a": "agent",
                            "b": "first",
                            "match_w": 1,
                            "match_l": 1,
                            "match_d": 0,
                            "match_win_rate": 0.5,
                        }
                    ]
                }
            ),
            BASE + "reports/sample/games.json": json.dumps(
                {
                    "summary": {"submission": 60086775},
                    "games": [game, {**game, "stem": "ep2_g0"}],
                }
            ),
            BASE + "logs/kaggle_episodes/60086775/episodes.jsonl": json.dumps(
                {"episode": 1, "type": "PUBLIC"}
            ),
            BASE + "reports/sample/games/ep1_g0.html": '<script id="data">'
            + json.dumps(replay)
            + "</script>",
        }

    def get_paginator(self, name):
        return self

    def paginate(self, Prefix, **kwargs):
        keys = [k for k in self.files if k.startswith(Prefix)]
        yield {
            "CommonPrefixes": [
                {"Prefix": p}
                for p in {Prefix + k[len(Prefix) :].split("/")[0] + "/" for k in keys}
            ],
            "Contents": [{"Key": k} for k in keys],
        }

    def get_object(self, Key, **kwargs):
        if Key not in self.files:
            raise ClientError({"Error": {"Code": "NoSuchKey"}}, "get")
        return {"Body": BytesIO(self.files[Key].encode())}

    def put_object(self, Key, Body, **kwargs):
        assert Key.startswith("reviews/v1/")
        self.files[Key] = Body.decode()


def test_loop(monkeypatch):
    monkeypatch.setenv("DASH_PASSWORD", AUTH[1])
    monkeypatch.setenv("S3_BUCKET", "synthetic")
    store = Bucket()
    c = create_app(store).test_client()
    assert c.get("/").status_code == 401
    assert c.get("/feedback.json").status_code == 401
    assert b"50.0%" in c.get("/run/" + RUN, auth=AUTH).data
    assert b"V11.3" in c.get("/run/" + RUN + "/sample", auth=AUTH).data
    assert c.get(URL.replace("ep1", "ep2"), auth=AUTH).status_code == 404
    data = c.get(URL + "?flag=Attack+available", auth=AUTH).data
    assert b"Step 2" in data and b"hidden" not in data
    form = {"pick": "0", "note": "<attack>"}
    assert c.post(URL + "?i=1", auth=AUTH, data=form).status_code == 403
    assert c.post(URL + "?i=0", auth=AUTH, data=form, headers=ORIGIN).status_code == 400
    assert c.post(URL + "?i=1", auth=AUTH, data=form, headers=ORIGIN).status_code == 303
    new = create_app(store).test_client()
    assert b"&lt;attack&gt;" in new.get("/reviews", auth=AUTH).data
    assert new.get("/feedback.json", auth=AUTH).json["reviews"][0]["preferred"] == 0


def test_locked(monkeypatch):
    monkeypatch.delenv("DASH_PASSWORD", raising=False)
    assert create_app().test_client().get("/").status_code == 403


def test_old_ladder(monkeypatch):
    monkeypatch.setenv("DASH_PASSWORD", AUTH[1])
    monkeypatch.setenv("S3_BUCKET", "synthetic")
    store = Bucket()
    del store.files[BASE + "logs/metrics.json"]
    store.files[BASE + "logs/runs.jsonl"] = json.dumps(
        {
            "env": "kaggle-ladder",
            "submission": 60086775,
            "ladder": 9,
            "won": 4,
            "lost": 5,
            "not_done": 0,
        }
    )
    assert b"4 W" in create_app(store).test_client().get("/run/" + RUN, auth=AUTH).data


def test_password_boundary_and_throttle(monkeypatch):
    monkeypatch.setenv("S3_BUCKET", "synthetic")
    monkeypatch.setenv("DASH_PASSWORD", "abcde")
    assert create_app(Bucket()).test_client().get("/").status_code == 403
    monkeypatch.setenv("DASH_PASSWORD", "abcdef")
    c = create_app(Bucket()).test_client()
    valid = ("trainer", "abcdef")
    assert c.get("/", auth=valid).status_code == 200
    for _ in range(5):
        assert c.get("/", auth=AUTH).status_code == 401
    assert c.get("/", auth=valid).status_code == 429
    monkeypatch.setattr("dashboard.app.monotonic", lambda: 10**12)
    assert c.get("/", auth=valid).status_code == 200


def ladder_store():
    from dashboard.health import AUDIT, PASS

    store = Bucket()
    store.files = {
        k.replace(RUN, AUDIT).replace(
            "sample", "20261219-065200_kaggle-ladder-60086775"
        ): v
        for k, v in store.files.items()
    }
    for key, data in store.files.items():
        if key.endswith("episodes.jsonl"):
            store.files[key] = json.dumps(
                {
                    "episode": 1,
                    "type": "PUBLIC",
                    "result": "lost",
                    "our_status": "DONE",
                    "statuses": ["DONE", "DONE"],
                }
            )
        if key.endswith("games.json"):
            meta = json.loads(data)
            meta["games"][0].update(tags={PASS: 1}, prizes=[6, 0], end="deck ran out")
            store.files[key] = json.dumps(meta)
        if key.endswith(".html"):
            store.files[key] = data.replace("Attack available", PASS)
    return store


def test_scorecard(monkeypatch):
    from dashboard.health import AUDIT

    monkeypatch.setenv("DASH_PASSWORD", AUTH[1])
    monkeypatch.setenv("S3_BUCKET", "synthetic")
    c = create_app(ladder_store()).test_client()
    data = c.get("/", auth=AUTH).data
    assert b"0 / 1 wins" in data and b"1 / 1" in data and b"V11.2 positions" in data
    response = c.get(
        f"/run/{AUDIT}/20261219-065200_kaggle-ladder-60086775?metric=zero&result=lost",
        auth=AUTH,
    )
    assert b"ep1_g0" in response.data and b"ep2_g0" not in response.data


def test_diagnostics():
    from dashboard.health import summarize, trade, wilson

    assert wilson(32, 73) == (33.0, 55.2)
    rows = [
        {"type": "PUBLIC", "episode": 9, "our_status": "ERROR", "result": "lost"},
        {"type": "VALIDATION", "episode": 10},
    ]
    summary = summarize(rows, [])
    assert summary["n"] == 0 and summary["errors"] == 1 and summary["rate"] is None
    steps = [
        {"t": t, "p": p, "ctx": "MAIN", "b": [{"prizes": a}, {"prizes": b}]}
        for t, p, a, b in [(2, 1, 6, 6), (3, 0, 6, 4), (4, 1, 3, 4)]
    ]
    assert trade(steps, 0, 1) == (2, 3)
    assert trade(steps[:-1], 0, 1) is None


def battery_fixture():
    us = {
        "prize": [0] * 6,
        "active": [{"id": 641}],
        "bench": [{"id": 1406, "energies": [8, 8, 8, 5, 5]}],
        "hand": [{"id": 1126}],
    }
    cur = {"players": [us, {"prize": [0] * 3}], "turn": 3}
    sel = {
        "context": 0,
        "option": [
            {"type": 10, "area": 4, "index": 0},
            {"type": 7, "index": 0},
            {"type": 14},
        ],
    }
    row = {
        "event": "decision",
        "player": 0,
        "obs": {"current": cur, "select": sel},
        "choice": [0],
    }
    return [
        row,
        {**row, "choice": [2]},
        {"event": "final", "obs": {"current": cur}},
        {"event": "result", "a_seat": 0, "winner": 1},
    ]


def test_optional_actions():
    from dashboard.playbook import inspect_game

    lines = battery_fixture()
    g = inspect_game(lines)
    assert g["misses"] == {"1126": 0}
    assert g["flags"]["boot"] == 0 and g["flags"]["loaded"] == 0
    assert g["flags"]["blank"] == 2
    assert "double" not in g["flags"]
    lines[1]["choice"] = [1]
    assert not inspect_game(lines)["misses"]


def test_experiment(monkeypatch):
    import gzip

    from dashboard.playbook import RUNS

    monkeypatch.setenv("DASH_PASSWORD", AUTH[1])
    monkeypatch.setenv("S3_BUCKET", "synthetic")
    monkeypatch.setitem(RUNS, "matched", (RUN, 1, "Matched search"))

    class Storage(Bucket):
        def put_object(self, Key, Body, **kwargs):
            assert Key.startswith("experiments/battery-v1/")
            self.files[Key] = Body.decode()

        def get_object(self, Key, **kwargs):
            if Key.endswith(".gz"):
                return {
                    "Body": BytesIO(
                        gzip.compress(
                            "\n".join(map(json.dumps, battery_fixture())).encode()
                        )
                    )
                }
            return super().get_object(Key, **kwargs)

    store = Storage()
    key = (
        BASE
        + "replays/20261219-153215_battery-original-vs-agent/m0001_g0_aseat0.jsonl.gz"
    )
    store.files[key] = ""
    app = create_app(store)
    c = app.test_client()
    assert c.get("/experiments").status_code == 401
    assert (
        c.post(
            "/experiments", auth=AUTH, headers=ORIGIN, data={"name": "shell"}
        ).status_code
        == 400
    )
    assert (
        c.post("/experiments", auth=AUTH, data={"name": "matched"}).status_code == 403
    )
    assert (
        c.post(
            "/experiments", auth=AUTH, headers=ORIGIN, data={"name": "matched"}
        ).status_code
        == 303
    )
    app.extensions["battery_jobs"].shutdown()
    fresh = create_app(store)
    result = fresh.test_client().get("/experiments", auth=AUTH)
    assert b"Audit complete" in result.data
    assert b"m0001_g0_aseat0?i=0" in result.data
    assert b"Precious Trolley" in result.data
    del store.files[key]
    fresh.test_client().post(
        "/experiments", auth=AUTH, headers=ORIGIN, data={"name": "matched"}
    )
    fresh.extensions["battery_jobs"].shutdown()
    assert b"Incomplete" in fresh.test_client().get("/experiments", auth=AUTH).data


def test_latest_trainer_desk(monkeypatch):
    from dashboard.health import AUDIT

    monkeypatch.setenv("DASH_PASSWORD", AUTH[1])
    monkeypatch.setenv("S3_BUCKET", "synthetic")
    store = ladder_store()
    latest = "20261220-021918_b5ef1b8c-07b0-4f"
    group = "20261219-065200_kaggle-ladder-60139876"
    store.files.update(
        {
            k.replace(AUDIT, latest).replace("60086775", "60139876"): v.replace(
                "60086775", "60139876"
            )
            for k, v in store.files.items()
        }
    )
    c = create_app(store).test_client()
    root = c.get("/", auth=AUTH)
    assert b"V11.5" in root.data and b"Which play" in root.data
    assert b"V11.2 positions" not in root.data
    assert b"V11.2 positions" in c.get("/health/" + AUDIT, auth=AUTH).data
    url = f"/run/{latest}/{group}"
    assert c.get("/games", auth=AUTH).location == url
    assert b"V11.5 games" in c.get(url, auth=AUTH).data
    assert b"Save review" in c.get(url + "/ep1_g0?i=1", auth=AUTH).data


def test_sequence_review(monkeypatch):
    monkeypatch.setenv("DASH_PASSWORD", AUTH[1])
    monkeypatch.setenv("S3_BUCKET", "synthetic")
    store = Bucket()
    key = BASE + "reports/sample/games/ep1_g0.html"
    store.files[key] = store.files[key].replace('"p": 1', '"p": 0')
    c = create_app(store).test_client()
    data = {"note": "Plan from the lead", "start": "0", "pick": "0"}
    assert c.post(URL + "?i=1", auth=AUTH, headers=ORIGIN, data=data).status_code == 303
    assert c.get("/feedback.json", auth=AUTH).json["reviews"][0]["start"] == 0
    assert (
        c.post(
            URL + "?i=1", auth=AUTH, headers=ORIGIN, data={**data, "start": "2"}
        ).status_code
        == 400
    )


def test_expert_display(monkeypatch):
    monkeypatch.setenv("DASH_PASSWORD", AUTH[1])
    monkeypatch.setenv("S3_BUCKET", "synthetic")
    store = Bucket()
    stem = "ep131215265_g0_aseat0"
    store.files = {
        k.replace("ep1_g0", stem): v.replace("ep1_g0", stem)
        for k, v in store.files.items()
    }
    store.files[BASE + "logs/kaggle_episodes/60086775/episodes.jsonl"] = json.dumps(
        {"episode": 131215265, "type": "PUBLIC"}
    )
    entry = {
        "options": ["Named attack", "Pass"],
        "played": [1],
        "actual": "Pass",
        "default": "Named attack",
        "reason": "test",
    }
    store.files[f"review-audits/v116/{RUN}/sample/{stem}.json"] = json.dumps(
        {
            "steps": {"1": entry},
            "control": {"1": entry},
            "notes": {"1": {"start": 1, "goal": "check move"}},
        }
    )
    c = create_app(store).test_client()
    page = c.get(URL.replace("ep1_g0", stem) + "?i=1", auth=AUTH)
    assert (
        page.status_code == 200
        and b"V11.6" in page.data
        and b"Named attack" in page.data
    )
