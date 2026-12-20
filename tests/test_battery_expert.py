import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import battery_expert
import battery_review
import run_matches
from test_battery_challenge import ROOT, state


def test_expert_positions(tmp_path, monkeypatch):
    monkeypatch.chdir(ROOT)
    folder = tmp_path / "expert"
    battery_expert.stage(folder)
    path = str(folder / "main.py")
    ns = run_matches.load_like_kaggle(path)
    cfg = {"__raw_path__": path}
    ns["__agent__"]({"select": None}, cfg)
    ns["agent_folder"](cfg)

    def pick(o):
        idx, why = ns["choose"](o)
        assert ns["is_valid"](idx, o["select"])
        assert why.startswith("battery policy")
        return idx

    def options(area, n):
        return [{"type": 3, "area": area, "index": i} for i in range(n)]

    assert pick(state(1, options(2, 2), hand=[639, 118, 1079, 641])) == [1]
    evo = [{"type": 9, "index": 0, "inPlayArea": i, "inPlayIndex": 0} for i in (4, 5)]
    assert pick(state(0, evo, bench=[639], hand=[640])) == [1]
    obs = state(4, options(5, 2), bench=[641, 1406])
    obs["current"]["players"][0]["bench"][1]["energies"] = [8, 8, 8, 5, 5]
    assert pick(obs) == [1]
    assert pick(
        state(
            7,
            options(1, 3),
            deck=[{"id": c} for c in (641, 1406, 640)],
            hand=[640, 641],
            bench=[639],
            maxCount=2,
        )
    ) == [2]
    assert pick(
        state(7, options(1, 2), deck=[{"id": c} for c in (745, 747)], bench=[746])
    ) == [1]
    assert pick(state(0, [evo[1], {"type": 14}], bench=[1387], hand=[1406])) == [1]
    assert pick(
        state(0, [{"type": 7, "index": 0}, {"type": 14}], bench=[1406], hand=[1387])
    ) == [1]
    assert pick(
        state(
            0,
            [{"type": 13, "attackId": 1748}, {"type": 7, "index": 0}],
            active=1406,
            energies=[8, 8, 8, 5, 5],
            hand=[1387],
        )
    ) == [0]
    assert sum(map(len, battery_review.CASES)) == 16
    assert (
        sum(len({idx for idx, _ in row.values()}) for row in battery_review.CASES) == 13
    )
