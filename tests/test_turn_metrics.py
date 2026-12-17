"""v11 step 1: per-turn measurement (tools/turn_metrics.py) on hand-built replays, the regret
probe's noise-safe regret (tools/turn_regret.py), and the runner's search capture."""

import gzip
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import run_matches
import turn_metrics as tm
import turn_regret as tr

ATTACK = {"type": 13, "attackId": 1}
END = {"type": 14}
RETREAT = {"type": 12}
PLAY = {"type": 7, "index": 0, "area": 2}


def mon(serial, cid=100, hp=100, max_hp=100):
    return {"serial": serial, "id": cid, "hp": hp, "maxHp": max_hp, "energies": [], "preEvolution": []}


def pl(active, bench=(), prizes=6, deck=30):
    return {"active": [active] if active else [], "bench": list(bench), "benchMax": 5, "prize": [None] * prizes,
            "deckCount": deck, "handCount": 5, "hand": [], "discard": []}


def obs(turn, me, players, options, ctx=0, result=-1):
    return {"current": {"turn": turn, "yourIndex": me, "firstPlayer": 0, "result": result, "players": players,
                        "energyAttached": False, "supporterPlayed": False},
            "select": {"context": ctx, "minCount": 1, "maxCount": 1, "option": options}, "logs": []}


def dec(player, o, choice, search=None):
    return {"event": "decision", "player": player, "turn": o["current"]["turn"], "choice": [choice], "obs": o,
            **({"search": search} if search else {})}


def game_lines(winner=0, a_seat=0):
    """P0 goes first. T1: P0 ends with an attack available? no (turn 1); T2: P1 attacks P0's active
    for 30; T3: P0 attacks and knocks out P1's active (1 prize), P1 promotes; T4: P1 ends turn
    with an attack available; final: P0 wins."""
    a0, b0, b1 = mon(1), mon(2), mon(3)
    t1 = obs(1, 0, [pl(a0), pl(b0, [b1])], [PLAY, END])
    t2 = obs(2, 1, [pl(a0), pl(b0, [b1])], [ATTACK, END])
    a0_hit = mon(1, hp=70)
    t3 = obs(3, 0, [pl(a0_hit), pl(b0, [b1])], [ATTACK, RETREAT, END])
    t4 = obs(4, 1, [pl(a0_hit, prizes=5), pl(b1)], [ATTACK, END])
    fin = obs(4, 0, [pl(a0_hit, prizes=0), pl(None)], [], result=winner)
    search = {"cands": [0, 2], "means": {"0": 600.0, "2": -100.0}, "base": 2, "chosen": 0}
    return [
        {"event": "start", "decks": [[1] * 60, [2] * 60], "reverse": False},
        dec(0, t1, 1), dec(1, t2, 0), dec(0, t3, 0, search), dec(1, t4, 1),
        {"event": "final", "obs": {**fin, "logs": [{"type": 23, "reason": 3}]}},
        {"event": "result", "winner": winner, "a_seat": a_seat, "agents": ["agents/x", "first"]},
    ]


def test_vanished_and_damage_by_serial_and_by_lineage():
    before = pl(mon(1, hp=50), [mon(2)])
    after = pl(mon(2, hp=80))
    assert [m["serial"] for m in tm.vanished(before, after)] == [1]
    assert tm.damage_dealt(before, after) == 20 + 50  # 20 new counters + the 50 HP the KO'd one had left
    no_serial = {"active": [{"id": 200, "hp": 90, "maxHp": 120, "preEvolution": [{"id": 100}]}], "bench": []}
    was = {"active": [{"id": 100, "hp": 60, "maxHp": 60, "preEvolution": []}], "bench": []}
    assert tm.vanished(was, no_serial) == []  # evolved, not knocked out


def test_turn_records_label_damage_prizes_and_tags():
    g = tm.game_turns(game_lines(), tm.Judge(None), {})
    recs = {r["turn"]: r for r in g["records"]}
    assert g["first"] == 0 and g["end"] == "no Pokémon in play"
    assert recs[2]["player"] == 1 and recs[2]["damage"] == 30 and recs[2]["attacked"]
    assert recs[3]["kos"] == 1 and recs[3]["prizes_taken"] == 1 and recs[3]["damage"] == 100
    assert recs[3]["reply_prizes"] == 0 and recs[3]["prize_diff_2"] == 1
    assert abs(recs[3]["pred_value"] - 0.8) < 1e-9 and recs[3]["searched"] == 1 and recs[3]["overrides"] == 1
    assert recs[4]["end_tags"] == ["attack available, not used"] and not recs[4]["attacked"]
    assert recs[1]["bench_empty_end"] and not recs[2]["bench_empty_end"]


def test_summary_and_report_run_end_to_end(tmp_path, capsys):
    run = tmp_path / "run1"
    run.mkdir()
    for m, winner in ((0, 0), (1, 1)):
        with gzip.open(run / f"m000{m}_g0_aseat0.jsonl.gz", "wt") as f:
            for ln in game_lines(winner=winner):
                f.write(json.dumps(ln) + "\n")
    games = tm.analyze([str(run)], tm.Judge(None), {})
    s = tm.summarize(games, {("run1/m0000_g0_aseat0.jsonl.gz", 3): {"regret": 0.1, "pred_damage": 80.0,
                                                                    "pred_ko": 0.5, "pred_prizes": 1.0,
                                                                    "pred_reply_prizes": 0.0, "pred_v": 0.7}})
    a = s["agents/x"]
    assert a["games"] == 2 and a["game_win_rate"] == 0.5
    assert a["attack_prizes"]["all"]["ko_turns"] == 0.5  # A's turns 1 and 3 in each game
    assert a["choose"]["turns_probed"] == 1 and a["chain"]["damage_mae"] == 20.0
    assert a["coverage"]["win_chance_pred (agent search)"] == 0.5
    tm.print_report(s, tm.Judge(None))
    assert "Turn -> attack" in capsys.readouterr().out


def test_auc_and_calibration():
    assert tm.auc([0.1, 0.4, 0.35, 0.8], [0, 0, 1, 1]) == 0.75
    assert tm.auc([0.5, 0.5], [0, 1]) == 0.5
    cal = tm.calibration([(0.1, 0), (0.9, 1), (0.95, 1)])
    assert cal[0]["n"] == 1 and cal[-1]["won"] == 1.0


def test_split_regret_ignores_noise_and_finds_a_real_gap():
    # same value everywhere except noise that favours a different option in each half
    noisy = {0: [0.5, 0.5, 0.5, 0.5], 1: [0.6, 0.4, 0.4, 0.6]}
    assert tr.split_regret(noisy, 0)[0] == 0.0
    real = {0: [0.4, 0.4, 0.4, 0.4], 1: [0.6, 0.6, 0.6, 0.6]}
    regret, best = tr.split_regret(real, 0)
    assert abs(regret - 0.2) < 1e-9 and best == 1
    assert tr.candidates({"option": [{}] * 5}, 3, 3) == [3, 0, 1]


def test_runner_keeps_search_inputs_and_captures_logged_searches():
    o = {"select": {}, "current": {}, "search_begin_input": "x"}
    assert "search_begin_input" not in run_matches.obs_view(o)
    assert run_matches.obs_view(o, keep_input=True)["search_begin_input"] == "x"

    class Core:
        def log_search(self, rec):
            return None

    agent = run_matches.Agent("first", 0)
    agent.module = {"search_core": Core(), "__agent__": None}
    agent._watch_search()
    agent.module["search_core"].log_search({"candidates": [1, 2], "means": {"1": 5.0, "2": 9.0}, "v6": 1, "chosen": 2})
    info = agent.search_info()
    assert info["chosen"] == 2 and info["base"] == 1 and info["source"] == "log_search"


def test_daily_games_measure_both_seats_and_an_agents_own_chain(tmp_path):
    run = tmp_path / "daily"
    run.mkdir()
    lines = game_lines(winner=0)
    lines[-1] = {"event": "result", "winner": 0, "a_seat": None, "agents": ["daily-top", "daily-top"]}
    lines[3]["pred"] = {"damage": 60, "ko": 1.0, "prizes": 1, "reply_prizes": 0, "win": 0.9}  # P0's turn 3
    with gzip.open(run / "e77_g0.jsonl.gz", "wt") as f:
        for ln in lines:
            f.write(json.dumps(ln) + "\n")
    games = tm.analyze([str(run)], tm.Judge(None), {})
    s = tm.summarize(games, {})["daily-top"]
    assert s["both_seats"] and s["turns"] == 4 and s["game_win_rate"] == 0.5
    assert s["attack_prizes"]["won"]["ko_turns"] == 0.5 and s["attack_prizes"]["lost"]["attacked"] == 0.5
    assert s["non_prize"]["losses_by"] == {"no Pokémon in play": 1}
    assert s["agent_chain"]["damage"]["mae"] == 40 and s["agent_chain"]["ko (Brier)"]["brier"] == 0.0
    assert s["match"]["first_win_rate"] == 1.0 and s["match"]["second_win_rate"] == 0.0


def test_daily_turns_rebuilds_an_episode_and_keeps_search_inputs(tmp_path):
    import daily_turns

    o = obs(1, 0, [pl(mon(1)), pl(mon(2))], [ATTACK, END])
    o["current"]["round"] = 1
    o["search_begin_input"] = "blob"
    fin = obs(1, 0, [pl(mon(1)), pl(None)], [], result=0)
    replay = {"statuses": ["DONE", "DONE"], "steps": [
        [{"status": "ACTIVE", "observation": {}, "action": None, "visualize": [fin]}, {"status": "INACTIVE"}],
        [{"status": "ACTIVE", "observation": {}, "action": [1] * 60},
         {"status": "ACTIVE", "observation": {}, "action": [2] * 60}],
        [{"status": "ACTIVE", "observation": o, "action": None}, {"status": "INACTIVE", "observation": {}}],
        [{"status": "DONE", "observation": {}, "action": [0]}, {"status": "DONE", "observation": {}}],
    ]}
    games = daily_turns.episode_games(replay)
    assert len(games) == 1 and games[0]["winner"] == 0
    got = daily_turns.write_game(tmp_path / "e1_g0.jsonl.gz", games[0], {"episode": 1})
    assert got == {"decisions": 1, "with_input": 1}
    assert daily_turns.episode_games({**replay, "statuses": ["DONE", "ERROR"]}) == []


def test_move_models_play_each_side_with_its_own_deck():
    class MP:
        def policy_for(self, deck):
            return ("model", deck[0])

    class Core:
        generic_choice = "generic"

    tr._W.pop("move_policy", None)
    assert tr.side_policies(Core(), lambda: "agent", [[1], [2]], 0) == ("agent", "generic")
    tr._W["move_policy"] = MP()
    try:
        assert tr.side_policies(Core(), lambda: "agent", [[1], [2]], 1) == (("model", 2), ("model", 1))
    finally:
        tr._W.pop("move_policy", None)
