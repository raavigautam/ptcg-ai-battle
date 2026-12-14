"""Kaggle episode replays rebuild into runner replays; synthetic data, no data/ or network (CI)."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import kaggle_episodes as ke


def obs(turn, idx, rnd=1):
    return {"select": {"option": [{"type": 14}]}, "remainingOverageTime": 600.0,
            "current": {"turn": turn, "yourIndex": idx, "round": rnd, "players": []}}


def agent(status, action=None, observation=None, reward=None):
    return {"status": status, "action": action, "observation": observation or {}, "reward": reward}


def replay(sub_seat=1):
    final = {"current": {"result": 1, "players": []}, "logs": [{"type": "Result", "result": 1}]}
    steps = [
        [{**agent("ACTIVE"), "visualize": [final]}, agent("INACTIVE")],
        [agent("ACTIVE", [1] * 60), agent("ACTIVE", [2] * 60)],
        [agent("ACTIVE", None, obs(1, 0)), agent("INACTIVE")],
        [agent("INACTIVE", [0]), agent("ACTIVE", None, obs(2, 1))],
        [agent("DONE", None, {}, -1), agent("DONE", [0], {}, 1)],
    ]
    agents = [{"SubmissionId": 111}, {"SubmissionId": 222}]
    if sub_seat == 0:
        agents.reverse()
    return {"steps": steps, "rewards": [-1, 1], "info": {"TeamNames": ["them", "us"], "Agents": agents}}


def test_finds_our_seat_by_submission_id():
    assert ke.our_seat(replay(1), "222", []) == 1
    assert ke.our_seat(replay(0), "222", []) == 0


def test_finds_our_seat_by_any_of_our_team_names():
    teams = ["Bridgerunners", "Gautam Reddy"]
    assert ke.our_seat({"info": {"TeamNames": ["netaro", "Bridgerunners"]}}, "9", teams) == 1
    assert ke.our_seat({"info": {"TeamNames": ["Gautam Reddy", "x"]}}, "9", teams) == 0
    assert ke.our_seat({"info": {"TeamNames": ["Gautam Reddy", "Gautam Reddy"]}}, "9", teams) == 0
    assert ke.our_seat({"info": {"TeamNames": ["a", "b"]}}, "9", teams) is None


def test_episode_record_and_games():
    rec, games = ke.episode_record("42", replay(1), 1)
    assert rec["result"] == "won" and rec["opponent"] == "them" and rec["our_status"] == "DONE"
    assert rec["opponent_deck"] == [1] * 60
    assert len(games) == 1 and games[0]["winner"] == 1
    decisions = [ln for ln in games[0]["lines"] if ln["event"] == "decision"]
    assert [d["player"] for d in decisions] == [0, 1]
