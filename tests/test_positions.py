"""Saved-position tests for v1's rules (stage 1 of the eval setup).

Each test builds a small game state in the engine's observation format (checked with
tools/probe.py on real games) and asserts the move the play rules in docs/deck.md call for.
They need no engine, so they run on CI.
"""

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

spec = importlib.util.spec_from_file_location("agent_v1", ROOT / "agents" / "v8" / "main.py")
v1 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(v1)

_serial = iter(range(1000, 100000))


def card(cid, player=0):
    return {"id": cid, "serial": next(_serial), "playerIndex": player}


def mon(cid, hp=None, energies=(), player=0, new=False):
    info = v1.POKEMON.get(cid)
    max_hp = info[0] if info else (hp or 100)
    return {**card(cid, player), "hp": max_hp if hp is None else hp, "maxHp": max_hp,
            "appearThisTurn": new, "energies": list(energies), "energyCards": [],
            "tools": [], "preEvolution": []}


def player(hand=(), active=None, bench=(), prizes=6, deck=30, idx=0):
    return {"active": [active] if active else [], "bench": list(bench), "benchMax": 5,
            "deckCount": deck, "discard": [], "hand": [card(c, idx) for c in hand],
            "handCount": len(hand), "prize": [None] * prizes}


def obs(me, opp, options, context=0, turn=4, minc=1, maxc=1, deck=None, **cur):
    return {"select": {"type": 0, "context": context, "minCount": minc, "maxCount": maxc,
                       "option": options, "deck": deck, "effect": None},
            "logs": [],
            "current": {"turn": turn, "yourIndex": 0, "firstPlayer": 1, "result": -1,
                        "players": [me, opp], "stadium": [], **cur}}


def opp_player(active=None, bench=()):
    return player(active=active or mon(722, player=1), bench=bench, idx=1)


END = {"type": v1.T_END}
ATTACK = {"type": v1.T_ATTACK, "attackId": 928}


def play(i):
    return {"type": v1.T_PLAY, "index": i}


def chosen(o, memory=None):
    v1._memory.update({"turn": None, "opp_prizes": None, "ko_last_turn": False, "item_lock_turn": None, "xboot": None,
                       "walls": set(), "hit": None, **(memory or {})})
    choice, reason = v1.choose(o)
    assert v1.is_valid(choice, o["select"]), (choice, reason)
    return choice, reason


def test_attacks_instead_of_ending_turn():
    me = player(active=mon(v1.KANGASKHAN, energies=[0, 0, 0]))
    choice, _ = chosen(obs(me, opp_player(), [ATTACK, END]))
    assert choice == [0]


def test_benches_a_basic_before_attacking():
    me = player(hand=[v1.BELDUM], active=mon(v1.KANGASKHAN, energies=[0, 0, 0]))
    choice, reason = chosen(obs(me, opp_player(), [play(0), ATTACK, END]))
    assert choice == [0], reason


def test_rare_candy_into_metagross_before_attacking():
    me = player(hand=[v1.RARE_CANDY, v1.METAGROSS], active=mon(v1.KANGASKHAN, energies=[0, 0, 0]),
                bench=[mon(v1.BELDUM)])
    choice, reason = chosen(obs(me, opp_player(), [play(1), play(0), ATTACK, END]))
    assert choice == [1] and "Rare Candy" in reason


def test_no_rare_candy_on_a_beldum_benched_this_turn():
    me = player(hand=[v1.RARE_CANDY, v1.METAGROSS], active=mon(v1.KANGASKHAN, energies=[0, 0, 0]),
                bench=[mon(v1.BELDUM, new=True)])
    choice, _ = chosen(obs(me, opp_player(), [play(0), ATTACK, END]))
    assert choice == [1]


def test_x_boot_before_manual_attach():
    me = player(hand=[v1.E_METAL], active=mon(v1.METAGROSS), bench=[mon(v1.LATIAS)])
    options = [{"type": v1.T_ATTACH, "index": 0, "inPlayArea": 4, "inPlayIndex": 0},
               {"type": v1.T_ABILITY, "area": 4, "index": 0}, END]
    choice, reason = chosen(obs(me, opp_player(), options))
    assert choice == [1] and reason == "X-Boot"


def test_metal_energy_goes_to_the_metal_attacker():
    me = player(hand=[v1.E_METAL], active=mon(v1.LATIAS, energies=[5, 5, 0]),
                bench=[mon(v1.METAGROSS, energies=[8])])
    options = [{"type": v1.T_ATTACH, "index": 0, "inPlayArea": 4, "inPlayIndex": 0},
               {"type": v1.T_ATTACH, "index": 0, "inPlayArea": 5, "inPlayIndex": 0}, END]
    choice, _ = chosen(obs(me, opp_player(), options))
    assert choice == [1]


def test_free_pivot_to_ready_attacker_with_latias():
    me = player(active=mon(v1.BELDUM), bench=[mon(v1.LATIAS), mon(v1.METAGROSS, energies=[8, 8, 5])])
    options = [{"type": v1.T_RETREAT}, END]
    choice, reason = chosen(obs(me, opp_player(), options))
    assert choice == [0], reason


def test_goes_first():
    me = player()
    o = obs(me, opp_player(), [{"type": v1.T_YES}, {"type": v1.T_NO}], context=v1.X_GO_FIRST)
    assert chosen(o)[0] == [0]


def test_setup_active_prefers_kangaskhan_over_beldum():
    me = player(hand=[v1.BELDUM, v1.KANGASKHAN, v1.LATIAS])
    options = [{"type": v1.T_CARD, "area": 2, "index": i, "playerIndex": 0} for i in range(3)]
    o = obs(me, player(idx=1), options, context=v1.X_SETUP_ACTIVE, turn=0)
    assert chosen(o)[0] == [1]


def test_setup_bench_takes_beldum_and_latias():
    me = player(hand=[v1.BELDUM, v1.LATIAS, v1.CLEFAIRY], active=mon(v1.KANGASKHAN))
    options = [{"type": v1.T_CARD, "area": 2, "index": i, "playerIndex": 0} for i in range(3)]
    o = obs(me, player(idx=1), options, context=v1.X_SETUP_BENCH, turn=0, minc=0, maxc=3)
    assert sorted(chosen(o)[0]) == [0, 1]


def test_search_takes_metagross_when_candy_and_beldum_ready():
    me = player(hand=[v1.RARE_CANDY], active=mon(v1.KANGASKHAN), bench=[mon(v1.BELDUM)])
    deck = [card(v1.LATIAS), card(v1.METAGROSS), card(v1.BOSS)]
    options = [{"type": v1.T_CARD, "area": 1, "index": i, "playerIndex": 0} for i in range(3)]
    o = obs(me, opp_player(), options, context=v1.X_TO_HAND, minc=0, maxc=1, deck=deck)
    assert chosen(o)[0] == [1]


def test_discard_keeps_metagross_and_candy():
    me = player(hand=[v1.METAGROSS, v1.RARE_CANDY, v1.JUDGE, v1.ENERGY_RECYCLER], active=mon(v1.KANGASKHAN))
    options = [{"type": v1.T_CARD, "area": 2, "index": i, "playerIndex": 0} for i in range(4)]
    o = obs(me, opp_player(), options, context=v1.X_DISCARD, minc=2, maxc=2)
    assert sorted(chosen(o)[0]) == [2, 3]


def test_promote_ready_attacker():
    me = player(bench=[mon(v1.BELDUM), mon(v1.METAGROSS, energies=[8, 8, 5]), mon(v1.LATIAS)])
    options = [{"type": v1.T_CARD, "area": 5, "index": i, "playerIndex": 0} for i in range(3)]
    o = obs(me, opp_player(), options, context=v1.X_TO_ACTIVE)
    assert chosen(o)[0] == [1]


def test_damage_target_prefers_knockout_on_mega():
    me = player(active=mon(v1.SKARMORY, energies=[8, 8, 0]))
    opp = opp_player(active=mon(722, player=1), bench=[mon(723, hp=200, player=1)])
    options = [{"type": v1.T_CARD, "area": 4, "index": 0, "playerIndex": 1},
               {"type": v1.T_CARD, "area": 5, "index": 0, "playerIndex": 1}]
    o = obs(me, opp, options, context=v1.X_TARGET)
    assert chosen(o)[0] == [1]


def test_missing_cost():
    assert v1.missing_cost(mon(v1.METAGROSS, energies=[8, 5])) == 1
    assert v1.missing_cost(mon(v1.METAGROSS, energies=[5, 5, 5])) == 1
    assert v1.missing_cost(mon(v1.LATIAS, energies=[8, 8, 8])) == 2
    assert v1.missing_cost(mon(v1.KANGASKHAN, energies=[8, 5, 0])) == 0


# ---- v2: positions from the v1 error analysis (evals/error_analysis/2026-12-14_v1-vs-first.md)

def deck_opts(n):
    return [{"type": v1.T_CARD, "area": 1, "index": i, "playerIndex": 0} for i in range(n)]


def test_second_turn_combo_rare_candy_before_attaching():
    me = player(hand=[v1.E_METAL, v1.RARE_CANDY, v1.METAGROSS], active=mon(v1.KANGASKHAN),
                bench=[mon(v1.LATIAS), mon(v1.BELDUM)])
    options = [{"type": v1.T_ATTACH, "index": 0, "inPlayArea": 4, "inPlayIndex": 0},
               {"type": v1.T_ATTACH, "index": 0, "inPlayArea": 5, "inPlayIndex": 1}, play(1), END]
    choice, reason = chosen(obs(me, opp_player(), options))
    assert choice == [2] and "Rare Candy" in reason


def test_second_turn_combo_attach_completes_metagross_then_pivot():
    gross = mon(v1.METAGROSS, energies=[8, 5])
    me = player(hand=[v1.E_METAL], active=mon(v1.KANGASKHAN), bench=[mon(v1.LATIAS), gross])
    options = [{"type": v1.T_ATTACH, "index": 0, "inPlayArea": 4, "inPlayIndex": 0},
               {"type": v1.T_ATTACH, "index": 0, "inPlayArea": 5, "inPlayIndex": 1}, END]
    assert chosen(obs(me, opp_player(), options))[0] == [1]
    gross["energies"].append(8)
    choice, reason = chosen(obs(me, opp_player(), [{"type": v1.T_RETREAT}, END]))
    assert choice == [0], reason


def test_first_turn_search_takes_metagross_once_beldum_is_down():
    me = player(active=mon(v1.KANGASKHAN), bench=[mon(v1.BELDUM, new=True)])
    deck = [card(v1.LATIAS), card(v1.METAGROSS), card(v1.KANGASKHAN)]
    o = obs(me, opp_player(), deck_opts(3), context=v1.X_TO_HAND, minc=0, maxc=1, deck=deck)
    assert chosen(o)[0] == [1]


def test_trainer_search_takes_rare_candy_over_trolley_once_the_bench_has_pokemon():
    me = player(active=mon(v1.KANGASKHAN), bench=[mon(v1.BELDUM, new=True), mon(v1.LATIAS), mon(v1.GENESECT)])
    deck = [card(v1.TROLLEY), card(v1.RARE_CANDY), card(v1.POFFIN)]
    o = obs(me, opp_player(), deck_opts(3), context=v1.X_TO_HAND, minc=0, maxc=1, deck=deck)
    assert chosen(o)[0] == [1]


def test_search_starts_the_line_without_any_beldum():
    me = player(active=mon(v1.KANGASKHAN))
    deck = [card(v1.METAGROSS), card(v1.BELDUM), card(v1.LATIAS)]
    o = obs(me, opp_player(), deck_opts(3), context=v1.X_TO_HAND, minc=0, maxc=1, deck=deck)
    assert chosen(o)[0] == [1]


def test_x_boot_skips_a_ready_metagross():
    me = player(active=mon(v1.KANGASKHAN),
                bench=[mon(v1.METAGROSS, energies=[8, 5, 8]), mon(v1.METAGROSS)])
    options = [{"type": v1.T_CARD, "area": 5, "index": i, "playerIndex": 0} for i in range(2)]
    o = obs(me, opp_player(), options, context=v1.X_ATTACH_TARGET)
    assert chosen(o)[0] == [1]


def test_promote_keeps_latias_on_the_bench():
    me = player(bench=[mon(v1.LATIAS), mon(v1.METAGROSS, energies=[8])])
    options = [{"type": v1.T_CARD, "area": 5, "index": i, "playerIndex": 0} for i in range(2)]
    assert chosen(obs(me, opp_player(), options, context=v1.X_TO_ACTIVE))[0] == [1]


def test_ultra_ball_discard_keeps_candy_and_latias():
    me = player(hand=[v1.RARE_CANDY, v1.LATIAS, v1.JUDGE, v1.ENERGY_RECYCLER], active=mon(v1.KANGASKHAN),
                bench=[mon(v1.BELDUM)])
    options = [{"type": v1.T_CARD, "area": 2, "index": i, "playerIndex": 0} for i in range(4)]
    o = obs(me, opp_player(), options, context=v1.X_DISCARD, minc=2, maxc=2)
    assert sorted(chosen(o)[0]) == [2, 3]


def test_lillie_does_not_shuffle_away_the_combo():
    me = player(hand=[v1.LILLIE, v1.RARE_CANDY, v1.METAGROSS], active=mon(v1.KANGASKHAN), bench=[mon(v1.BELDUM)])
    choice, reason = chosen(obs(me, opp_player(), [play(0), play(1), END]))
    assert choice != [0], reason


def test_search_before_attaching():
    me = player(hand=[v1.E_METAL, v1.ULTRA_BALL, v1.JUDGE, v1.ENERGY_RECYCLER], active=mon(v1.KANGASKHAN),
                bench=[mon(v1.BELDUM)])
    options = [{"type": v1.T_ATTACH, "index": 0, "inPlayArea": 5, "inPlayIndex": 0}, play(1), END]
    choice, reason = chosen(obs(me, opp_player(), options))
    assert choice == [1], reason


# ---- v2.1: positions from v2's losses (thin bench)

def test_first_turn_trainer_search_fills_an_empty_bench_first():
    me = player(active=mon(v1.KANGASKHAN), bench=[mon(v1.BELDUM, new=True)])
    deck = [card(v1.RARE_CANDY), card(v1.TROLLEY)]
    o = obs(me, opp_player(), deck_opts(2), context=v1.X_TO_HAND, minc=0, maxc=1, deck=deck, turn=2)
    assert chosen(o)[0] == [1]


def test_lillie_draws_with_only_one_combo_piece():
    me = player(hand=[v1.LILLIE, v1.RARE_CANDY], active=mon(v1.KANGASKHAN), bench=[mon(v1.BELDUM)])
    assert chosen(obs(me, opp_player(), [play(0), END]))[0] == [0]


def test_promote_latias_over_the_second_beldum():
    me = player(bench=[mon(v1.LATIAS), mon(v1.BELDUM)])
    options = [{"type": v1.T_CARD, "area": 5, "index": i, "playerIndex": 0} for i in range(2)]
    assert chosen(obs(me, opp_player(), options, context=v1.X_TO_ACTIVE))[0] == [0]
