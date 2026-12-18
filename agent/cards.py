"""v11.2: card numbers from card_table.json (docs/strategy/v11.2.md).

Plumbing, not a model: card_table.json is built from the competition's card list by
tools/build_card_table.py (numbers only: kind, HP, prizes, stage, retreat, printed damage, costs, types).
v11's chain, features and move models read cards through this module only.
"""

import json
from pathlib import Path

TABLE_PATH = Path(__file__).with_name("card_table.json")
_table: dict | None = None
_attacks: dict | None = None

# card_table.json row (tools/build_card_table.py FIELDS)
(K_KIND, K_HP, K_PRIZES, K_STAGE, K_RETREAT, K_DMG, K_MINCOST, K_MAXCOST, K_TYPE, K_WEAK, K_RESIST, K_ABILITY,
 K_BENCH_ATK, K_COND_ATK, K_TRAINER, K_ACE, K_ETYPE) = range(17)
POKEMON, TRAINER, ENERGY = 0, 1, 2


def table() -> dict:
    """card id (int) -> stats row; {} if the table is missing."""
    global _table, _attacks
    if _table is None:
        try:
            raw = json.loads(TABLE_PATH.read_text())
            _table = {int(k): v for k, v in raw["cards"].items()}
            _attacks = {int(k): v for k, v in raw.get("attacks", {}).items()}
        except (OSError, ValueError, KeyError):
            _table, _attacks = {}, {}
    return _table


def attacks(cid) -> list:
    """[[damage, [cost type numbers]], ...] for a Pokémon id; [] if unknown."""
    table()
    return (_attacks or {}).get(cid, [])


def field(cid, k: int, default=0):
    row = table().get(cid)
    return row[k] if row and len(row) > k else default


def has_table() -> bool:
    return bool(table())


def mons(zone) -> list[dict]:
    return [m for m in zone or [] if m]


def energy_count(m: dict) -> int:
    return len(m.get("energies") or m.get("energyCards") or [])


def energy_types(m: dict) -> list[int]:
    return [e for e in (m.get("energies") or []) if isinstance(e, int)]


def prize_value(m: dict) -> int:
    row = table().get(m.get("id"))
    if row and row[K_KIND] == POKEMON and row[K_PRIZES]:
        return int(row[K_PRIZES])
    return 2 if (m.get("maxHp") or 0) >= 190 else 1


def missing(have: list[int], cost: list[int]) -> int:
    """Energies still needed to pay `cost` with the types in `have` (0 = Colorless)."""
    have = list(have)
    short = 0
    for t in [c for c in cost if c != 0]:
        if t in have:
            have.remove(t)
        else:
            short += 1
    return short + max(0, sum(1 for c in cost if c == 0) - len(have))


def effective(dmg: int, attacker, target: dict | None) -> int:
    """Printed damage after the target's weakness (x2) and resistance (-30)."""
    if not target or dmg <= 0:
        return dmg
    t = field(attacker.get("id"), K_TYPE, -1)
    if t < 0:
        return dmg
    if field(target.get("id"), K_WEAK, -1) == t:
        dmg *= 2
    if field(target.get("id"), K_RESIST, -1) == t:
        dmg = max(0, dmg - 30)
    return dmg


def best_attack(m: dict | None, target: dict | None) -> tuple[int, int]:
    """(best effective damage among attacks payable now, fewest energies missing for a damaging attack)."""
    if not m:
        return 0, 4
    have, best, miss = energy_types(m), 0, 4
    for dmg, cost in attacks(m.get("id")):
        k = missing(have, cost)
        if dmg > 0:
            miss = min(miss, k)
        if k == 0:
            best = max(best, effective(dmg, m, target))
    return best, miss
