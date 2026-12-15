"""Saved positions for v6's fixes (docs/strategy/v6.md), taken from sub-v5's leaderboard
losses (evals/error_analysis/2026-12-15_sub-v5-leaderboard.md).

Fix 1 `seen_wall`: a Pokémon that keeps its HP after our attack is a wall for the rest of
the game, whatever its card. `keep_nonex`: against any wall, keep Deoxys and Metang.
Fix 2 `recycler_type`: Energy Recycler before X-Boot when one energy type runs out.
Fix 3 `attack_lock`: a ready Active the engine offers no attack retreats into one that can.

The wall in these tests is a stand-in card id: detection must not depend on the card.
"""

from test_positions import ATTACK, END, card, chosen, mon, obs, play, player, v1

M_EN, P_EN = 8, 5
WALL = 9001  # stands in for Sylveon (sub-v5 attacked one for 0 on 19 turns, ep130616440_g1)
LUCARIO = v1.MEGA_LUCARIO


def opp(active, bench=()):
    return player(active=active, bench=list(bench), idx=1)


def retreat():
    return {"type": v1.T_RETREAT}


def xboot_opt():
    return {"type": v1.T_ABILITY, "area": 4, "index": 0}


def gross(hp=340):
    return mon(v1.METAGROSS, hp=hp, energies=[M_EN, M_EN, P_EN])


# ---------------------------------------------------------------- Fix 1: walls seen in play
def attack_then_look(hp_after):
    """ep130616440_g1 T20-T22: Metagross ex attacks the wall, then we look again next turn."""
    wall = mon(WALL, hp=110, player=1)
    me = player(active=gross(), bench=[mon(v1.BELDUM)])
    chosen(obs(me, opp(wall), [ATTACK, END], turn=20))
    later = {**wall, "hp": hp_after}
    v1.choose(obs(me, opp(later), [ATTACK, END], turn=22))
    return v1._memory["walls"]


def test_a_hit_that_leaves_hp_unchanged_marks_a_wall():
    assert attack_then_look(110) == {(WALL, True)}
    assert v1.damage(v1.METAGROSS, mon(WALL, hp=110, player=1), None) == 0
    assert v1.damage(v1.DEOXYS, mon(WALL, hp=110, player=1), None) > 0  # only our ex are walled


def test_a_hit_that_does_damage_marks_nothing():
    assert attack_then_look(10) == set()


def test_seen_wall_switch_off_marks_nothing_used(monkeypatch):
    monkeypatch.setattr(v1, "OFF", {"seen_wall"})
    attack_then_look(110)
    assert v1.damage(v1.METAGROSS, mon(WALL, hp=110, player=1), None) == 200


def sylveon_board():
    # ep130616440_g1 T18-T20: our attacks did 0 to Sylveon; Boss's Orders in hand, Mega Lucario
    # ex on their bench, a powered Metagross ex Active. We attacked for 0 instead.
    me = player(hand=[v1.BOSS, v1.E_METAL], active=gross(), bench=[mon(v1.BELDUM)])
    return obs(me, opp(mon(WALL, hp=110, player=1), [mon(LUCARIO, hp=340, player=1)]), [play(0), ATTACK, END])


def test_boss_around_a_seen_wall():
    choice, reason = chosen(sylveon_board(), memory={"walls": {(WALL, True)}})
    assert choice == [0], reason


def test_boss_switch_off_attacks_the_wall(monkeypatch):
    monkeypatch.setattr(v1, "OFF", {"seen_wall"})
    choice, reason = chosen(sylveon_board(), memory={"walls": {(WALL, True)}})
    assert choice == [1], reason


def walled_by_seen_wall():
    me = player(active=gross(), bench=[mon(v1.LATIAS), mon(v1.DEOXYS, energies=[P_EN, P_EN, P_EN])])
    return obs(me, opp(mon(WALL, hp=110, player=1)), [retreat(), ATTACK, END])


def test_pays_retreat_into_deoxys_against_a_seen_wall():
    choice, reason = chosen(walled_by_seen_wall(), memory={"walls": {(WALL, True)}})
    assert choice == [0], reason


def test_no_retreat_without_the_wall_seen():
    choice, reason = chosen(walled_by_seen_wall())
    assert choice == [1], reason


def ultra_ball_discard(wall):
    # sub-v5 discarded Metang 8 times in 10 Crustle games: v5 kept it only with no Deoxys.
    me = player(hand=[v1.DEOXYS, v1.METANG, v1.E_METAL, v1.NIGHT_STRETCHER], active=gross())
    opts = [{"type": v1.T_CARD, "area": 2, "index": i, "playerIndex": 0} for i in range(4)]
    return obs(me, opp(wall), opts, context=v1.X_DISCARD, minc=2, maxc=2)


def test_ultra_ball_keeps_deoxys_and_metang_against_crustle():
    choice, reason = chosen(ultra_ball_discard(mon(v1.CRUSTLE, hp=150, player=1)))
    assert sorted(choice) == [2, 3], reason


def test_ultra_ball_keeps_both_against_a_seen_wall():
    choice, reason = chosen(ultra_ball_discard(mon(WALL, hp=110, player=1)), memory={"walls": {(WALL, True)}})
    assert sorted(choice) == [2, 3], reason


def test_keep_nonex_switch_off_discards_metang(monkeypatch):
    monkeypatch.setattr(v1, "OFF", {"keep_nonex"})
    choice, reason = chosen(ultra_ball_discard(mon(v1.CRUSTLE, hp=150, player=1)))
    assert 1 in choice, reason


# ---------------------------------------------------------------- Fix 2: Energy Recycler per type
def out_of_metal():
    # 101 of 137 idle turns in sub-v5's losses had no energy in hand. Here all but one Metal
    # Energy are in the discard; X-Boot would find only Psychic.
    me = player(hand=[v1.ENERGY_RECYCLER], active=mon(v1.METAGROSS, energies=[P_EN]), bench=[mon(v1.BELDUM)])
    me["discard"] = [card(M_EN) for _ in range(8)]
    return obs(me, opp(mon(LUCARIO, hp=340, player=1)), [play(0), xboot_opt(), END])


def test_energy_recycler_before_x_boot_when_metal_runs_out():
    choice, reason = chosen(out_of_metal())
    assert choice == [0], reason


def test_recycler_type_switch_off_x_boots_first(monkeypatch):
    monkeypatch.setattr(v1, "OFF", {"recycler_type"})
    choice, reason = chosen(out_of_metal())
    assert choice == [1], reason


# ---------------------------------------------------------------- Fix 3: attack lock
def latias_locked(turn=12):
    # sub-v5: after Eon Blade, Latias ex stayed Active with a ready attacker benched (2 losses).
    # The engine offers no attack; retreat is free (Skyliner).
    me = player(active=mon(v1.LATIAS, energies=[P_EN, P_EN, M_EN]), bench=[gross()])
    return obs(me, opp(mon(LUCARIO, hp=340, player=1)), [retreat(), END], turn=turn)


def test_locked_latias_retreats_into_a_ready_attacker():
    choice, reason = chosen(latias_locked())
    assert choice == [0], reason


def test_attack_lock_switch_off_ends_the_turn(monkeypatch):
    monkeypatch.setattr(v1, "OFF", {"attack_lock"})
    choice, reason = chosen(latias_locked())
    assert choice == [1], reason


def test_no_lock_on_the_first_turn():
    assert not v1.attack_locked(v1.Board(latias_locked(turn=1)))
