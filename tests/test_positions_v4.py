"""Saved positions for v4's rules (docs/strategy/v4.md, owner's updates of 2026-12-14).

Mega Excadrill ex evolves on the bench and is charged to 5 Energy; it is never promoted
unready; a Psychic attacker gets the energy when the opponent's Active is weak to Psychic.
Card numbers checked on Railway (run 20261214-180937_940be13c-1c34-4d).
"""

from pathlib import Path

from test_positions import END, chosen, mon, obs, player, v1

M_EN, P_EN = 8, 5
HYDRAPPLE = 150


def opp(active, bench=()):
    return player(active=active, bench=list(bench), idx=1)


def evolve(hand_i, area, idx=0):
    return {"type": v1.T_EVOLVE, "index": hand_i, "inPlayArea": area, "inPlayIndex": idx}


def retreat():
    return {"type": v1.T_RETREAT}


def bench_opts(n, player_index=0):
    return [{"type": v1.T_CARD, "area": 5, "index": i, "inPlayArea": 5, "inPlayIndex": i,
             "playerIndex": player_index} for i in range(n)]


def lucario(hp=340):
    return mon(v1.MEGA_LUCARIO, hp=hp, player=1)


def test_every_pokemon_in_the_deck_has_a_rules_entry():
    # The Meowth ex lesson (docs/lessons-learned.md): a card the rules don't know can't be played well.
    ids = [int(x) for x in (Path(__file__).resolve().parents[1] / "agents" / "v8" / "deck.csv").read_text().split()]
    energy = {v1.E_METAL, v1.E_PSYCHIC}
    trainers = v1.ITEMS | {v1.LILLIE, v1.PETREL, v1.BOSS, v1.JUDGE, v1.FULL_METAL_LAB}
    unknown = sorted({c for c in ids if c not in v1.POKEMON and c not in energy and c not in trainers})
    assert unknown == []


def test_excadrill_damage_200_then_330_with_two_extra_energy():
    board = v1.Board(obs(player(active=mon(v1.METAGROSS)), opp(mon(HYDRAPPLE, hp=330, player=1)), [END]))
    three = mon(v1.EXCADRILL, energies=[M_EN] * 3)
    five = mon(v1.EXCADRILL, energies=[M_EN] * 3 + [P_EN] * 2)
    assert v1.hits(three, board.opp_active, board) == 200
    assert v1.hits(five, board.opp_active, board) == 330


def test_no_excadrill_evolution_in_the_active_spot():
    me = player(hand=[v1.EXCADRILL], active=mon(v1.DRILBUR), bench=[mon(v1.BELDUM)])
    choice, reason = chosen(obs(me, opp(mon(9003, player=1)), [evolve(0, v1.A_ACTIVE), END]))
    assert choice == [1], reason


def test_excadrill_evolves_on_the_bench():
    me = player(hand=[v1.EXCADRILL], active=mon(v1.GENESECT), bench=[mon(v1.DRILBUR)])
    choice, reason = chosen(obs(me, opp(mon(9003, player=1)), [evolve(0, v1.A_BENCH), END]))
    assert choice == [0], reason


def test_active_drilbur_retreats_to_evolve_on_the_bench():
    # Latias ex in play: Drilbur (a Basic) retreats for free, then evolves on the bench.
    me = player(hand=[v1.EXCADRILL], active=mon(v1.DRILBUR), bench=[mon(v1.LATIAS), mon(v1.GENESECT)])
    choice, reason = chosen(obs(me, opp(mon(9003, player=1)), [evolve(0, v1.A_ACTIVE), retreat(), END]))
    assert choice == [1], reason


def test_never_promote_unready_excadrill():
    me = player(bench=[mon(v1.EXCADRILL, energies=[M_EN]), mon(v1.DRILBUR)])
    choice, reason = chosen(obs(me, opp(mon(9003, player=1)), bench_opts(2), context=v1.X_TO_ACTIVE))
    assert choice == [1], reason


def test_ready_excadrill_is_promoted():
    me = player(bench=[mon(v1.EXCADRILL, energies=[M_EN] * 5), mon(v1.DEOXYS)])
    choice, reason = chosen(obs(me, opp(mon(HYDRAPPLE, hp=330, player=1)), bench_opts(2), context=v1.X_TO_ACTIVE))
    assert choice == [0], reason


def test_x_boot_charges_excadrill_to_five():
    # Excadrill can already attack (3 Metal) but 2 more make it 330; Genesect ex is benched and empty.
    me = player(active=mon(v1.METAGROSS, energies=[M_EN, M_EN, P_EN]),
                bench=[mon(v1.EXCADRILL, energies=[M_EN] * 3), mon(v1.GENESECT)])
    o = obs(me, opp(mon(HYDRAPPLE, hp=330, player=1)), bench_opts(2), context=v1.X_ATTACH_TARGET)
    choice, reason = chosen(o)
    assert choice == [0], reason


def test_x_boot_stops_at_five_on_excadrill():
    me = player(active=mon(v1.METAGROSS, energies=[M_EN, M_EN, P_EN]),
                bench=[mon(v1.EXCADRILL, energies=[M_EN] * 5), mon(v1.GENESECT)])
    o = obs(me, opp(mon(HYDRAPPLE, hp=330, player=1)), bench_opts(2), context=v1.X_ATTACH_TARGET)
    choice, reason = chosen(o)
    assert choice == [1], reason


def test_psychic_weakness_x_boot_goes_to_latias():
    # Mega Lucario ex (340 HP, weak to Psychic): Latias ex's 200 doubles to 400, a 3-prize knockout.
    me = player(active=mon(v1.METAGROSS, energies=[M_EN, M_EN, P_EN]),
                bench=[mon(v1.EXCADRILL, energies=[M_EN]), mon(v1.LATIAS)])
    o = obs(me, opp(lucario()), bench_opts(2), context=v1.X_ATTACH_TARGET)
    choice, reason = chosen(o)
    assert choice == [1], reason


def test_psychic_weakness_manual_energy_to_latias():
    me = player(hand=[v1.E_PSYCHIC], active=mon(v1.METAGROSS, energies=[M_EN, M_EN, P_EN]),
                bench=[mon(v1.EXCADRILL, energies=[M_EN]), mon(v1.LATIAS, energies=[P_EN, M_EN])])
    attach = [{"type": v1.T_ATTACH, "index": 0, "inPlayArea": 5, "inPlayIndex": i} for i in range(2)]
    choice, reason = chosen(obs(me, opp(lucario()), [*attach, v1.T_END and END]))
    assert choice == [1], reason


def test_then_pivot_into_latias_for_the_knockout():
    me = player(active=mon(v1.GENESECT), bench=[mon(v1.LATIAS, energies=[P_EN, P_EN, M_EN])])
    choice, reason = chosen(obs(me, opp(lucario()), [retreat(), END]))
    assert choice == [0], reason


def test_psychic_ko_switch_off(monkeypatch):
    monkeypatch.setattr(v1, "OFF", {"psychic_ko"})
    me = player(active=mon(v1.METAGROSS, energies=[M_EN, M_EN, P_EN]),
                bench=[mon(v1.EXCADRILL, energies=[M_EN]), mon(v1.LATIAS)])
    o = obs(me, opp(lucario()), bench_opts(2), context=v1.X_ATTACH_TARGET)
    assert chosen(o)[0] == [0]


def test_deoxys_damages_crustle():
    board = v1.Board(obs(player(active=mon(v1.DEOXYS)), opp(mon(v1.CRUSTLE, hp=150, player=1)), [END]))
    assert v1.damage(v1.DEOXYS, board.opp_active, board) == 120
    assert v1.damage(v1.EXCADRILL, board.opp_active, board) == 0


# ---- v4.1 (docs/strategy/v4.1.md)

def ability(area, idx=0):
    return {"type": v1.T_ABILITY, "area": area, "index": idx}


def test_evolve_excadrill_before_x_boot():
    me = player(hand=[v1.EXCADRILL], active=mon(v1.METAGROSS, energies=[M_EN, M_EN, P_EN]),
                bench=[mon(v1.DRILBUR), mon(v1.BELDUM), mon(v1.BELDUM)])
    choice, reason = chosen(obs(me, opp(mon(9003, player=1)), [ability(v1.A_ACTIVE), evolve(0, v1.A_BENCH), END]))
    assert choice == [1], reason


def test_night_stretcher_for_metagross_before_attacking():
    me = player(hand=[v1.NIGHT_STRETCHER], active=mon(v1.METAGROSS, energies=[M_EN, M_EN, P_EN]), bench=[mon(v1.BELDUM)])
    me["discard"] = [{"id": v1.METAGROSS, "serial": 990, "playerIndex": 0}]
    attack = {"type": v1.T_ATTACK, "attackId": 1}
    choice, reason = chosen(obs(me, opp(mon(9003, player=1)), [attack, {"type": v1.T_PLAY, "index": 0}, END]))
    assert choice == [1], reason


def test_no_x_boot_to_deoxys_in_a_neutral_matchup():
    me = player(active=mon(v1.GENESECT), bench=[mon(v1.METAGROSS, energies=[M_EN]), mon(v1.DEOXYS)])
    o = obs(me, opp(mon(9003, player=1)), bench_opts(2), context=v1.X_ATTACH_TARGET)
    assert chosen(o)[0] == [0]


def test_x_boot_to_deoxys_against_crustle():
    me = player(active=mon(v1.GENESECT), bench=[mon(v1.METAGROSS, energies=[M_EN]), mon(v1.DEOXYS)])
    o = obs(me, opp(mon(v1.CRUSTLE, hp=150, player=1)), bench_opts(2), context=v1.X_ATTACH_TARGET)
    assert chosen(o)[0] == [1]


def test_beldum_before_drilbur_on_the_bench():
    me = player(hand=[v1.DRILBUR, v1.BELDUM], active=mon(v1.GENESECT), bench=[mon(v1.BELDUM)])
    play = [{"type": v1.T_PLAY, "index": i} for i in range(2)]
    choice, reason = chosen(obs(me, opp(mon(9003, player=1)), [*play, END]))
    assert choice == [1], reason


def test_x_boot_powers_the_active_before_excadrill():
    # Run 20261214-183923 m0002_g0: Genesect ex Active one Metal short; X-Boot gave all four
    # energies to the benched Mega Excadrill ex and Genesect ex never attacked.
    me = player(active=mon(v1.GENESECT, energies=[M_EN, P_EN]),
                bench=[mon(v1.METAGROSS), mon(v1.EXCADRILL)])
    o = obs(me, opp(mon(9003, hp=260, player=1)),
            [{"type": v1.T_CARD, "area": 4, "index": 0, "inPlayArea": 4, "inPlayIndex": 0, "playerIndex": 0},
             *bench_opts(2)], context=v1.X_ATTACH_TARGET)
    choice, reason = chosen(o)
    assert choice == [0], reason



def test_excadrill_uses_maximum_drilling_not_undermine():
    # v4.1 lost games (run 20261214-183923): Excadrill chose Undermine (#1747, 90) in 462 of 462 attacks.
    me = player(active=mon(v1.EXCADRILL, energies=[M_EN, M_EN, M_EN, P_EN, P_EN]), bench=[mon(v1.BELDUM)])
    opts = [{"type": v1.T_ATTACK, "attackId": v1.UNDERMINE}, {"type": v1.T_ATTACK, "attackId": v1.MAXIMUM_DRILLING}, END]
    choice, reason = chosen(obs(me, opp(mon(HYDRAPPLE, hp=330, player=1)), opts))
    assert choice == [1], reason


def test_excadrill_still_attacks_with_undermine_alone():
    me = player(active=mon(v1.EXCADRILL, energies=[M_EN, M_EN]), bench=[mon(v1.BELDUM)])
    opts = [{"type": v1.T_ATTACK, "attackId": v1.UNDERMINE}, END]
    choice, reason = chosen(obs(me, opp(mon(9003, hp=60, player=1)), opts))
    assert choice == [0], reason
