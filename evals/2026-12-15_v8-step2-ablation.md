# v8 step 2: feature-group ablation on the re-extraction (2026-12-15)

Run `20261215-185859_b5f4b095-021c-41` (commit `3d92e9a`). Plan: [strategy v8](../docs/strategy/v8.md);
baseline: [record](2026-12-15_v8-step2-baseline.md). One extraction pass, one ablation loop
(owner's cap).

## Data

`extract_value_features.py --whole-day --days 5 --episodes 3000 --bucket-games 1500`:
7.0 minutes, **0 errors** (whole-day zips, ~0.7 GB each, 20–30 s to download; the 429 problem
is gone).

- 87,250 states (82,406 Kaggle from 6,718 games; 4,844 bucket from 1,498 games), 3,208
  episodes/matches; win rate 0.521. 116 losses-only bucket folders dropped (16,782 states).
- Split by episode: train 73,859, held out 13,391 (496 episodes).
- Each state keeps a compact board and both 60-card decks. Shown cards were in the player's
  own logged deck on 100.0% of boards (decks line up with the boards).
- Base features recomputed from boards vs the stored rows: max |dx| 5.8e-08.

## Archetypes (g4)

The 12,080 real decks of the training split clustered into 19 groups; 11 are played by at
least 36 decks (0.3%) and kept, covering 99.7% of decks. Sizes: 3743, 2980, 1551, 823, 813,
521, 449, 419, 339, 218, 190 (then 22, 5, 2 and singletons). Signatures hold 9–14 core cards.
So the playground has about 11 real archetypes today, not 12+ hidden ones; the cap of 48 was
never reached.

## Ablation (MLP held-out AUC, keep if +0.002)

| Features | AUC | Gain | Kept |
|---|---|---|---|
| base | 0.7971 |  | yes |
| base+g1 (typed energy, KO reach) | 0.8073 | +0.0102 | yes |
| base+g1+g2 (hand, tools, abilities, stadium) | 0.8052 | −0.0021 | no |
| base+g1+g3 (Pokémon-id counts) | 0.8147 | +0.0074 | no (g4 better) |
| base+g1+g4 (archetypes) | **0.8157** | +0.0084 | **yes** |
| base+g1+g3+g4 | 0.8095 | +0.0022 | no |

g3 and g4 carry much the same signal (which deck is on the table); together they did worse
than either, likely overfitting on 200+ inputs. g4 is smaller (24 inputs vs 64 per side) and
deck-level, so it wins. g2 (our own hand) did not help a state value.

## Final model: base+g1+g4, 101 features, MLP 64,32 (33 epochs), 35.8 KB

| Model | AUC | Log loss | Brier |
|---|---|---|---|
| h7 (v7's heuristic) | 0.7233 | 0.6028 | 0.2099 |
| logreg | 0.7992 | 0.5362 | 0.1819 |
| gbdt (ceiling) | 0.8247 | 0.5065 | 0.1704 |
| **mlp** | **0.8157** | 0.5304 | 0.1768 |

| Phase | h7 | mlp | n |
|---|---|---|---|
| turns 1-6 | 0.604 | **0.719** | 6,584 |
| turns 7-14 | 0.803 | 0.883 | 5,869 |
| turns 15+ | 0.855 | 0.903 | 938 |

- vs v7's heuristic on the same held-out states: **+0.092 AUC** (baseline run: +0.066).
- Early game, the hard part in the baseline (0.668), is now 0.719: the new features help most
  where the base ones were weakest.
- The baseline's held-out set was different (27,850 states), so compare within this run: base
  0.797 → final 0.816 (+0.019).
- numpy forward pass vs scikit-learn: max |dp| 1.3e-07; the trainer's end-to-end check loads the
  weights through `agent/value_model.py`.

## Timing note

The first three ablation fits took seconds (19:07:00–19:07:12); the identity step (g3, g4,
g3+g4: three fits) took ~20 minutes, ending 19:26:54. The log does not give per-fit epochs, so
the cause is not confirmed; the wider inputs (g3 adds 128) likely needed more epochs before early
stopping. Not a problem for one ablation loop; log epochs per fit if it is rerun.

## Next

Weights are in the bucket and the session scratchpad, **not in `agent/`**: shipping them turns the
model on in every A/B. With the owner's OK: commit them to `agent/value_weights.npz`, then step 3
checks (no-op `AGENT_OFF=value_model` vs v7, leaf time, sample overrides) and the step 4 gate (2,000
paired small-budget + 400 full-budget vs v7).
