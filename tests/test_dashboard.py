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
