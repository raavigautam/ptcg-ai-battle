"""Step 3a's move models inside the agent (v11 4.3): how each opponent deck is played.

Vendored from tools/move_policy.py (same choices as agents/move_pilot), without its sys.path setup:
the submission ships only agent/, and Kaggle puts this folder on sys.path while main.py loads, so
these imports resolve then. Weights: agent/move_models/ (index.json + ft-*.npz / arch-*.npz /
generic.npz, from tools/opponent_model.py's agent-half run). Needs agent/card_table.json.

    mp = MovePolicy(folder)            # None-safe: a missing index gives a policy that plays generic
    mp.choose(obs, deck)               # obs: the acting player's observation dict; deck: their 60 ids
    mp.policy_for(deck)                # obs -> choice, for the whole-turn search's opponent side

A deck plays its main attacker's model from index.json, else generic.npz. Single pick: top option.
Multi-card pick: the count model's k (else minCount), then the top k. Anything the model doesn't cover, or
any failure: the first legal answer (v11.2: no generic rule player).
"""

import json
import os

try:  # v11.2: the v11 encoder and move-model loader
    import cards as vf
    import v11_features as pf
    import v11_move_model as policy_model
except ImportError:  # numpy missing (CI): every choice is the first legal answer
    pf = policy_model = vf = None
import v11_core


def main_attacker(deck) -> int | None:
    """The deck's Pokémon with the most prizes, then copies, then stage (tools/meta_report.py's grouping)."""
    if vf is None:
        return None
    tab = vf.table()
    counts: dict = {}
    for c in deck:
        counts[c] = counts.get(c, 0) + 1
    mons = [(row[vf.K_PRIZES], n, row[vf.K_STAGE], -cid, cid) for cid, n in counts.items()
            if (row := tab.get(cid)) and row[vf.K_KIND] == 0]
    return max(mons)[-1] if mons else None


class MovePolicy:
    def __init__(self, models_dir):
        self.dir = str(models_dir)
        try:
            with open(os.path.join(self.dir, "index.json")) as f:
                self.index = json.load(f)
        except (OSError, ValueError):
            self.index = {}
        self._models: dict = {}
        self._by_deck: dict = {}
        self.errors = 0

    def file_for(self, deck) -> str | None:
        entry = (self.index.get("decks") or {}).get(str(main_attacker(deck)))
        return (entry or {}).get("weights") or self.index.get("generic")

    def model_for(self, deck):
        key = tuple(sorted(deck))
        if key not in self._by_deck:
            name = self.file_for(deck) if policy_model is not None else None
            if name and name not in self._models:
                try:
                    self._models[name] = policy_model.PolicyModel.load(os.path.join(self.dir, name))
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
                        k = len(v11_core.first_legal(sel))
                    return order[:k]
            except Exception:  # noqa: BLE001 - a model failure plays the generic choice
                self.errors += 1
        return v11_core.first_legal(sel)

    def policy_for(self, deck):
        """A rollout policy (obs -> choice) for one player's deck."""
        deck = list(deck)

        def policy(obs):
            return self.choose(v11_core.to_dict(obs), deck)
        return policy
