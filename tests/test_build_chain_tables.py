"""tools/build_chain_tables.py (v11 step 3b): gust cards, the wall table, fitted heads and the test
score from hand-built daily-style replays (both seats top players), with a stand-in card table."""

import gzip
import json
import sys
from pathlib import Path

import pytest

pytest.importorskip("numpy")  # CI has no numpy; build_chain_tables needs it
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "agent"))
import build_chain_tables as bct
import cards as vf  # v11.2: the chain reads cards through agent/cards.py
import chain
import test_chain as tc

PLAY = {"type": 7, "index": 0, "area": 2}
ATTACK = {"type": 13, "attackId": 1}
END = {"type": 14}


def m(serial, cid, hp=None, energies=()):
    return {"serial": serial, "id": cid, "hp": tc.TABLE[cid][1] if hp is None else hp, "maxHp": tc.TABLE[cid][1],
            "energies": list(energies), "energyCards": [], "tools": [], "preEvolution": []}


def pl(active, bench=(), prizes=6, hand=()):
    return {"active": [active] if active else [], "bench": list(bench), "prize": [None] * prizes, "deckCount": 30,
            "handCount": len(hand), "hand": [{"id": c} for c in hand], "discard": []}


def obs(turn, me, players, options, result=-1):
    return {"current": {"turn": turn, "yourIndex": me, "firstPlayer": 0, "result": result, "players": players,
                        "energyAttached": False, "retreated": False},
            "select": {"context": 0, "minCount": 1, "maxCount": 1, "option": options}, "logs": []}


def dec(player, o, choice):
    return {"event": "decision", "player": player, "turn": o["current"]["turn"], "choice": [choice], "obs": o}


def game(winner=0):
    """P0 goes first. T3: P0 plays card 40 and P1's Active changes to the benched wall (13), then
    P0's Fire attacker hits it for 0. T4: P1 ends. P0 wins on the final board."""
    fire = m(1, 11, energies=[2])
    metal, wall = m(2, 10), m(3, 13)
    t1 = obs(1, 0, [pl(fire), pl(metal, [wall])], [END])
    t2 = obs(2, 1, [pl(fire), pl(metal, [wall])], [END])
    t3 = obs(3, 0, [pl(fire, hand=[40]), pl(metal, [wall])], [PLAY, ATTACK, END])
    t3b = obs(3, 0, [pl(fire), pl(wall, [metal])], [ATTACK, END])
    t4 = obs(4, 1, [pl(fire), pl(wall, [metal])], [END])
    fin = obs(5, 0, [pl(fire, prizes=0), pl(None)], [], result=winner)
    return [{"event": "start", "decks": [[11] * 60, [10] * 60]},
            dec(0, t1, 0), dec(1, t2, 0), dec(0, t3, 0), dec(0, t3b, 0), dec(1, t4, 0),
            {"event": "final", "obs": fin}, {"event": "result", "winner": winner, "a_seat": None}]


def write(folder: Path, n: int):
    folder.mkdir()
    for i in range(n):
        with gzip.open(folder / f"e{i}_g1.jsonl.gz", "wt") as f:
            for ln in game(winner=i % 2):
                f.write(json.dumps(ln) + "\n")


def setup_function():
    tc.setup_function()


def teardown_function():
    tc.teardown_function()


def test_fit_learns_gust_and_wall_and_scores(tmp_path, monkeypatch):
    monkeypatch.setattr(chain, "direct_value", lambda o, me: 0.6)
    write(tmp_path / "train", 25)
    write(tmp_path / "test", 4)
    tables, info = bct.fit([str(tmp_path / "train")], chain)
    assert tables["gust_ids"] == [40] and tables["switch_ids"] == []
    assert tables["wall"]["13"][0] < 0.2  # 0 of 70 from a non-ex attacker, 25 times
    assert set(tables["heads"]) == {"ko", "damage", "reply_ko", "reply_damage"}
    assert all(len(h) == len(chain.FEATURES) for h in tables["heads"].values())
    assert info["train_turns"] > 0 and len(tables["blend"]) == len(chain.BLEND_NAMES)
    s = bct.score([str(tmp_path / "test")], chain)
    assert s["turns"] > 0 and s["errors"] == 0 and s["ko_brier"] is not None
    assert s["walls"]["attacks_for_0"] == 4 and s["walls"]["foreseen_by_wall_table"] == 4
    json.dumps(tables)  # numbers and ids only, serialisable


def test_fitted_tables_load_back(tmp_path, monkeypatch):
    monkeypatch.setattr(chain, "direct_value", lambda o, me: 0.6)
    write(tmp_path / "train", 25)
    tables, _ = bct.fit([str(tmp_path / "train")], chain)
    path = tmp_path / "chain_tables.json"
    path.write_text(json.dumps(tables))
    monkeypatch.setattr(chain, "TABLES_PATH", path)
    chain.set_tables(None)
    assert chain.tables()["gust_ids"] == [40] and 40 in chain.tables()["_gust"]
    assert vf.has_table()
