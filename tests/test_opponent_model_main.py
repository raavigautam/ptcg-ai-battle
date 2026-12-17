"""tools/opponent_model.main() end to end on fake daily zips (synthetic Kaggle-format replays)."""

import json
import random
import sys
import zipfile
from pathlib import Path

import pytest

np = pytest.importorskip("numpy")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "agent"))
import extract_value_features as evf
import opponent_model as om
import policy_features as pf
import test_policy_model as tpm


def setup_function():
    tpm.setup_function()


def teardown_function():
    tpm.teardown_function()


def fake_days(WORK, monkeypatch):
    """Three fake daily zips of synthetic replays, wired into the tool."""
    rng = random.Random(1)
    DECKS = [[1] * 4 + [2] * 10 + [3] * 30 + [4] * 8 + [5] * 8,
             [6] * 4 + [2] * 12 + [3] * 28 + [4] * 8 + [5] * 8,
             [1] * 3 + [2] * 11 + [3] * 30 + [4] * 8 + [5] * 8]

    def make_obs(idx, turn, first, hands, discards):
        o = tpm.position()
        cur = o["current"]
        if idx == 1:
            cur["players"] = cur["players"][::-1]
        cur.update({"yourIndex": idx, "turn": turn, "firstPlayer": first})
        for p in (0, 1):
            pl = cur["players"][p]
            pl["discard"] = [{"id": c} for c in discards[p]]
            pl["hand"] = [{"id": c} for c in hands[p]] if p == idx else []
            pl["handCount"] = len(hands[p])
        rng.shuffle(o["select"]["option"])
        return o

    def replay(decks):
        first = rng.randrange(2)
        steps = [[{"status": "ACTIVE", "observation": {}, "action": None, "visualize": []}, {"status": "ACTIVE", "observation": {}, "action": None}],
                 [{"status": "ACTIVE", "observation": {}, "action": decks[0]}, {"status": "ACTIVE", "observation": {}, "action": decks[1]}]]
        finals = []
        for rnd in (1, 2):
            hands = [rng.sample(decks[0], 7), rng.sample(decks[1], 7)]
            discards = [[], []]
            for turn in range(1, 9):
                idx = first if turn % 2 == 1 else 1 - first
                for k in range(2):
                    o = make_obs(idx, turn, first, hands, discards)
                    o["current"]["round"] = rnd
                    ent = [{"status": "INACTIVE", "observation": {}, "action": None}, {"status": "INACTIVE", "observation": {}, "action": None}]
                    ent[idx] = {"status": "ACTIVE", "observation": o, "action": None}
                    steps.append(ent)
                    label = next(i for i, x in enumerate(o["select"]["option"]) if x.get("type") == pf.T_ATTACH and x.get("inPlayArea") == pf.A_ACTIVE)
                    nxt = [{"status": "INACTIVE", "observation": {}, "action": None}, {"status": "INACTIVE", "observation": {}, "action": None}]
                    nxt[idx] = {"status": "ACTIVE", "observation": o, "action": [label]}
                    steps.append(nxt)
                if hands[idx]:
                    discards[idx].append(hands[idx].pop())
                hands[idx].append(rng.choice(decks[idx]))
            fin = make_obs(0, 9, first, hands, discards)["current"]
            fin["result"] = rng.randrange(2)
            finals.append({"current": fin, "logs": []})
        steps[0][0]["visualize"] = finals
        return {"statuses": ["DONE", "DONE"], "steps": steps, "rewards": [1, -1], "info": {"TeamNames": [f"t{rng.randrange(4)}", f"t{rng.randrange(4)}"]}}

    days = {}
    ep = 1000
    for d in ("2026-12-16", "2026-12-15", "2026-12-14"):
        z = WORK / f"{d}.zip"
        eps = []
        with zipfile.ZipFile(z, "w") as zf:
            for _ in range(30):
                ep += 1
                zf.writestr(f"episodes/{ep}.json", json.dumps(replay([rng.choice(DECKS), rng.choice(DECKS)])))
                eps.append({"episode_id": str(ep), "avg_score": "1000"})
        days[d] = (z, eps)

    def csv_file(ref, name):
        if ref == evf.INDEX:
            return [{"date": d, "daily_dataset_slug": f"day-{d}"} for d in days]
        return days[ref.split("day-")[1]][1]

    monkeypatch.setattr(evf, "csv_file", csv_file)
    monkeypatch.setattr(evf, "day_zip", lambda ref: days[ref.split("day-")[1]][0])
    monkeypatch.setattr(om, "OUT", WORK / "out")
    monkeypatch.setattr(om, "DATA_DIR", WORK / "data")
    monkeypatch.setattr(om, "checkpoint", lambda: None)


def test_main_runs_end_to_end(tmp_path, monkeypatch):
    WORK = tmp_path
    fake_days(WORK, monkeypatch)
    monkeypatch.setattr(sys, "argv", ["opponent_model.py", "--days", "3", "--workers", "2", "--train-seats", "30", "--test-seats", "20",
                "--held-out", "2", "--min-share", "0.0", "--epochs", "3"])
    assert om.main() == 0

    res = json.loads((WORK / "out" / "opponent_model.json").read_text())
    assert res["summary"]["test_day"] == "2026-12-16" and res["summary"]["train_days"] == ["2026-12-15", "2026-12-14"]
    assert res["deck_belief"]["all"]["end game 1"]["n"] == 60
    assert res["hidden_cards"]["all turns"]["n"] > 0
    names = sorted(m["name"] for m in res["move_models"])
    assert names == ["arch-1", "generic"]  # archetype 2 held out: generic model only
    gen = next(m for m in res["move_models"] if m["name"] == "generic")
    assert "2" in gen["tests"]
    own = next(m for m in res["move_models"] if m["name"] == "arch-1")
    assert own["tests"]["1"]["all"]["turns"]["whole_turn"] is not None
    index = json.loads((WORK / "out" / "move_models" / "index.json").read_text())
    assert index["generic"] == "generic.npz" and index["decks"]["2"]["weights"] == "generic.npz"
    assert index["decks"]["1"] == {**index["decks"]["1"], "weights": "arch-1.npz", "own_model": True}
    import policy_model
    model = policy_model.PolicyModel.load(WORK / "out" / "move_models" / "arch-1.npz")
    assert len(model.ranking(tpm.position())) == 8
    assert (WORK / "out" / "deck_belief.json").exists() and (WORK / "out" / "move_models" / "arch-1.npz").exists()


def test_generalist_curve_and_finetune(tmp_path, monkeypatch):
    WORK = tmp_path
    fake_days(WORK, monkeypatch)
    monkeypatch.setattr(sys, "argv", ["opponent_model.py", "--days", "3", "--workers", "2", "--train-seats", "30",
                                      "--test-seats", "20", "--held-out", "2", "--min-share", "0.0", "--epochs", "2",
                                      "--gen-seats", "60", "--gen-test-seats", "30", "--gen-hidden", "16;32,16",
                                      "--gen-epochs", "2", "--curve", "0.5", "--finetune", "--ft-epochs", "2",
                                      "--half-life", "1", "--belief-days", "1"])
    assert om.main() == 0
    res = json.loads((WORK / "out" / "opponent_model.json").read_text())
    by = {m["name"]: m for m in res["move_models"]}
    assert {"arch-1", "gen-0", "gen-1", "gen-0-0.5", "generic", "ft-1"} <= set(by)
    assert by["generic"]["copy_of"] in ("gen-0", "gen-1") and by["ft-1"]["init"] == f"{by['generic']['copy_of']}.npz"
    assert by["gen-0-0.5"]["train_decisions"] < by["gen-0"]["train_decisions"]
    every = by["gen-1"]["tests"]["all"]["all"]
    assert every["every"]["n"] > 0 and every["ms"]["forward"] > 0 and every["ms"]["features"] > 0
    assert "2" in by["gen-0"]["tests"]  # held-out deck scored by the generalists
    assert res["summary"]["belief_days"] == ["2026-12-15"]
    index = json.loads((WORK / "out" / "move_models" / "index.json").read_text())
    assert index["decks"]["1"]["weights"] == "ft-1.npz" and index["decks"]["2"]["weights"] == "generic.npz"
    text = (WORK / "out" / "opponent_model.md").read_text()
    assert "Generalist and fine-tuning" in text
