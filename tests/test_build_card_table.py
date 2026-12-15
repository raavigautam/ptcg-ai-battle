"""tools/build_card_table.py parsing, on made-up rows (no card data needed)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import build_card_table as bct

S = bct.STAGE_COL


def row(**kw):
    base = {"Category": "n/a", S: "Basic Pokémon", "Rule": "n/a", "HP": "n/a", "Retreat": "n/a",
            "Move Name": "n/a", "Cost": "n/a", "Damage": "n/a"}
    return {**base, **kw}


def test_count_symbols():
    assert bct.count_symbols("{M}{M}") == 2
    assert bct.count_symbols("{M}●●") == 3
    assert bct.count_symbols("●") == 1
    assert bct.count_symbols("2") == 2
    assert bct.count_symbols("n/a") == 0
    assert bct.count_symbols("No cost") == 0


def test_pokemon_row_takes_max_damage_and_cost_range():
    rows = [row(HP="190", Rule="Pokémon ex", Retreat="2", **{S: "Stage 2 Pokémon"}, **{"Move Name": "A", "Cost": "{M}", "Damage": "30×"}),
            row(HP="190", Rule="Pokémon ex", Retreat="2", **{S: "Stage 2 Pokémon"}, **{"Move Name": "B", "Cost": "{M}{M}●", "Damage": "180"}),
            row(HP="190", Rule="Pokémon ex", Retreat="2", **{S: "Stage 2 Pokémon"}, **{"Move Name": "Ability X"})]
    assert bct.card_row(rows)[:8] == [0, 190, 2, 2, 2, 180, 1, 3]  # the Ability row is not an attack
    assert bct.card_row(rows)[bct.FIELDS.index("ability")] == 1


def test_mega_ex_is_three_prizes_and_trainer_is_blank():
    assert bct.card_row([row(HP="340", Rule="Mega Pokémon ex")])[2] == 3
    for sub, t in enumerate(("Item", "Supporter", "Pokémon Tool", "Stadium"), start=1):
        r = bct.card_row([row(**{S: t})])
        assert r[:8] == [1, 0, 0, 0, 0, 0, 0, 0] and r[bct.FIELDS.index("trainer")] == sub
    assert bct.card_row([row(**{S: "Basic Energy"})])[0] == 2
    assert bct.card_row([row(**{S: "Special Energy"})])[0] == 2
    assert bct.card_row([row(HP="60")])[4] == 0  # "n/a" retreat is free


def test_types_weakness_attacks_and_flags():
    f = bct.FIELDS.index
    rows = [row(HP="120", Type="Metal", Weakness="Fire×2", **{"Resistance (Type)": "Grass-30"},
                **{"Move Name": "A", "Cost": "{M}●", "Damage": "60",
                   "Effect Explanation": "This attack also does 20 damage to 1 of your opponent's Benched Pokémon."}),
            row(HP="120", Type="Metal", **{"Move Name": "B", "Cost": "{P}", "Damage": "n/a",
                                           "Effect Explanation": "Your opponent's Active Pokémon is now Confused."})]
    r = bct.card_row(rows)
    assert (r[f("type")], r[f("weakness")], r[f("resistance")]) == (8, 2, 1)
    assert (r[f("bench_attack")], r[f("cond_attack")], r[f("ability")]) == (1, 1, 0)
    assert bct.attacks_of(rows) == [[60, [8, 0]], [0, [5]]]
    assert bct.type_of("{R}") == 2 and bct.type_of("n/a") == -1


def test_basic_energy_type_and_ace_spec():
    f = bct.FIELDS.index
    assert bct.card_row([row(**{S: "Basic Energy", "Card Name": "Basic Metal Energy"})])[f("energy_type")] == 8
    assert bct.card_row([row(**{S: "Item"}, Rule="ACE SPEC")])[f("ace_spec")] == 1
