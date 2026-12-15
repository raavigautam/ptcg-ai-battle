# v8 step 2: baseline value model (base features)

Strategy: [docs/strategy/v8.md](../docs/strategy/v8.md). Owner's plan (2026-12-15): train the
baseline on the first extraction to get the benchmark held-out AUC, then one re-extraction with
compact boards and one ablation pass (g1, g2, then g3 / g4 / g3+g4).

## Data: first extraction

Run `20261215-163122_1152d3c2-5ff6-49` (`tools/extract_value_features.py`, base features only,
no boards), stopped at its 80-minute cap after 1,894 of 4,286 tasks:

| Source | Samples kept | Games |
|---|---|---|
| Kaggle daily episodes (top 30% by `avg_score`, newest 5 days) | 25,798 | 2,106 |
| Our bucket replays | 2,052 | 644 |
| Total | 27,850 (1,053 episodes / matches) | |

- 79 bucket folders saved losses-only were dropped (7,244 samples). Win label rate 0.52.
- 379 errors, all `429 Client Error: Too Many Requests` on `api.kaggle.com/v1/datasets.Data`
  (one request per episode file). They began after ~850 downloads in ~28 minutes; a
  `ListDatasets` call two minutes after the run still got 429 ("You have been rate limited").
  See lessons learned. Fix: `--whole-day` (one request per daily dataset).

## Baseline: held-out results

Run `20261215-175602_c132d0da-8768-43` (`tools/train_value_model.py`). Split by episode: train
23,238 states, held out 4,612 (175 episodes). MLP 64-32 on the 61 base features, 25.8 KB of
weights; numpy forward pass matches scikit-learn to 1.7e-07.

| Model | AUC | Log loss | Brier |
|---|---|---|---|
| h7 (v7's six-term `evaluate()`, calibrated) | 0.7344 | 0.5959 | 0.2066 |
| logreg | 0.7863 | 0.5451 | 0.1865 |
| gbdt (tree ceiling) | 0.8070 | 0.5238 | 0.1778 |
| **mlp (ships)** | **0.8001** | 0.5409 | 0.1832 |

| AUC by phase | h7 | logreg | gbdt | mlp | n |
|---|---|---|---|---|---|
| turns 1-6 | 0.611 | 0.648 | 0.674 | 0.668 | 2,277 |
| turns 7-14 | 0.812 | 0.868 | 0.889 | 0.878 | 2,015 |
| turns 15+ | 0.907 | 0.936 | 0.938 | 0.944 | 320 |

| AUC by source | h7 | logreg | gbdt | mlp | n |
|---|---|---|---|---|---|
| Kaggle | 0.731 | 0.786 | 0.807 | 0.799 | 4,305 |
| bucket | 0.775 | 0.789 | 0.794 | 0.800 | 307 |

Reading:
- The MLP beats v7's heuristic by +0.066 AUC overall and in every phase; the gap is largest
  mid-game (+0.066) and on Kaggle's games (+0.068), the leaves search scores most.
- Early turns are hard for every model (0.61-0.67): before a turn-6 board, the deck matchup and
  hidden hands decide more than the board. That is where g2 (hand) and g4 (archetypes) can help.
- The MLP sits 0.007 under the tree ceiling: capacity isn't the limit; features are.
- Bucket holds only 307 held-out states; its numbers are noisy.

This is the benchmark the ablation must beat: **MLP held-out AUC 0.8001**.

## Card table check (new fields)

Same run, `build_card_table.py --report` on the real CSV: 1,431 cards (1,196 Pokémon, 210
Trainers, 25 Energy). Type, Weakness and Resistance have no unmapped values on Pokémon rows; the
cost symbols inside braces are the eight typed energies (W D P F R G L M) plus ● for Colorless;
the 8 basic energies map to types 1-8; trainer kinds 83 Items, 69 Supporters, 29 Tools, 29
Stadiums; 29 ACE SPEC; 273 Pokémon with an Ability, 114 with a bench attack, 107 with a condition
attack.
