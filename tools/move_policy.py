"""Step 3a's move models as a rollout policy (v11 4.3, 5): pick an option for any deck at any decision.

For tools that play top players' decks inside the engine's forward model (step 1's tools/turn_regret.py:
the rest of the turn and the opponent's reply). The same models and choices as agents/move_pilot:

    from move_policy import MovePolicy
    mp = MovePolicy("reports/artifacts/move_models")      # index.json + arch-*.npz / ft-*.npz / generic.npz
    choice = mp.choose(obs, deck)                          # obs: the acting player's observation (dict);
                                                           # deck: that player's 60 card ids
    rollout_policy = mp.policy_for(deck)                   # obs -> [option indices], for search_core.rollout

A deck plays its main attacker's model from index.json (fine-tuned first), else `generic.npz` (held-out or
unknown decks). Single pick: the model's top option. Multi-card pick: the count model's k (else as many as
search_core.generic_choice takes), then the top k. Anything the model doesn't cover, or any failure:
search_core.generic_choice. Needs agent/card_table.json (features); numpy only at play time.
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "agent"))

import policy_features as pf
import policy_model
import search_core
import value_features as vf


def main_attacker(deck) -> int | None:
    """The deck's Pokémon with the most prizes, then copies, then stage (tools/meta_report.py's grouping)."""
    tab = vf.table()
    counts: dict = {}
    for c in deck:
        counts[c] = counts.get(c, 0) + 1
    mons = [(row[vf.K_PRIZES], n, row[vf.K_STAGE], -cid, cid) for cid, n in counts.items()
            if (row := tab.get(cid)) and row[vf.K_KIND] == 0]
    return max(mons)[-1] if mons else None


class MovePolicy:
    def __init__(self, models_dir):
        self.dir = Path(models_dir)
        self.index = json.loads((self.dir / "index.json").read_text())
        self._models: dict = {}
        self._by_deck: dict = {}

    def file_for(self, deck) -> str | None:
        entry = (self.index.get("decks") or {}).get(str(main_attacker(deck)))
        return (entry or {}).get("weights") or self.index.get("generic")

    def model_for(self, deck):
        key = tuple(sorted(deck))
        if key not in self._by_deck:
            name = self.file_for(deck)
            if name and name not in self._models:
                try:
                    self._models[name] = policy_model.PolicyModel.load(self.dir / name)
                except (OSError, ValueError, KeyError):
                    self._models[name] = None
            self._by_deck[key] = self._models.get(name) if name else None
        return self._by_deck[key]

    def choose(self, obs: dict, deck) -> list[int]:
        """Option indices for obs['select'] (always a legal-sized answer)."""
        sel = obs["select"]
        m = self.model_for(deck)
        if m is not None and pf.covered(obs):
            try:
                order = m.ranking(obs)
                if sorted(order) == list(range(len(sel["option"]))):
                    if pf.learnable(obs):
                        return [order[0]]
                    k = m.count(obs)
                    if not (isinstance(k, int) and sel["minCount"] <= k <= min(sel["maxCount"], len(sel["option"]))):
                        k = len(search_core.generic_choice(obs))
                    return order[:k]
            except Exception:  # noqa: BLE001, S110 - a model failure plays the generic choice
                pass
        return search_core.generic_choice(obs)

    def policy_for(self, deck):
        """A rollout policy (obs -> choice) for one player's deck; search_core.rollout takes one per player."""
        deck = list(deck)

        def policy(obs):
            return self.choose(search_core.to_dict(obs), deck)
        return policy
