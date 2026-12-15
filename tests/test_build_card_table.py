"""tools/build_card_table.py parsing, on made-up rows (no card data needed)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import build_card_table as bct

S = bct.STAGE_COL


def row(**kw):
    base = {"Category": "Pokémon", S: "Basic", "Rule": "", "HP": "", "Retreat": "", "Move Name": "",
            "Cost": "", "Damage": ""}
    return {**base, **kw}


def test_count_symbols():
    assert bct.count_symbols("{M}{M}{C}") == 3
    assert bct.count_symbols("2") == 2
    assert bct.count_symbols("Metal, Colorless") == 2
    assert bct.count_symbols("") == 0
    assert bct.count_symbols("-") == 0


def test_pokemon_row_takes_max_damage_and_cost_range():
    rows = [row(HP="190", Rule="Pokémon ex", Retreat="2", **{S: "Stage 2"}, **{"Move Name": "A", "Cost": "{M}", "Damage": "30+"}),
            row(HP="190", Rule="Pokémon ex", Retreat="2", **{S: "Stage 2"}, **{"Move Name": "B", "Cost": "{M}{M}{C}", "Damage": "180"})]
    assert bct.card_row(rows) == [0, 190, 2, 2, 2, 180, 1, 3]


def test_mega_ex_is_three_prizes_and_trainer_is_blank():
    assert bct.card_row([row(HP="340", Rule="Mega Evolution Pokémon ex")])[2] == 3
    assert bct.card_row([row(Category="Trainer", **{S: "Item"})]) == [1, 0, 0, 0, 0, 0, 0, 0]
    assert bct.card_row([row(Category="Energy", **{S: "Basic Energy"})])[0] == 2
