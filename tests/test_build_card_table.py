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
    assert bct.card_row(rows) == [0, 190, 2, 2, 2, 180, 1, 3]  # the Ability row is not an attack


def test_mega_ex_is_three_prizes_and_trainer_is_blank():
    assert bct.card_row([row(HP="340", Rule="Mega Pokémon ex")])[2] == 3
    for t in ("Item", "Supporter", "Pokémon Tool", "Stadium"):
        assert bct.card_row([row(**{S: t})]) == [1, 0, 0, 0, 0, 0, 0, 0]
    assert bct.card_row([row(**{S: "Basic Energy"})])[0] == 2
    assert bct.card_row([row(**{S: "Special Energy"})])[0] == 2
    assert bct.card_row([row(HP="60")])[4] == 0  # "n/a" retreat is free
