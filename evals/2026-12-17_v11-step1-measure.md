# v11 step 1: the measurement layer (built; first run on top players' games done)

[Strategy](../docs/strategy/v11.md), sections 6 and 8 step 1. Branch `claude/v11-step1-measure`, PR #33.

**Owner, 2026-12-17:** learn only from leaderboard data, and measure only the new model, not v8, v9 or
older agents. The first version of this step measured v8 and v9; its Railway run was cancelled before
it started, and the tools were reworked as below.

**Goal.** A per-turn measurement layer, checked on top players' leaderboard games: does each layer of
the chain (attack and knockouts, prizes over 2 turns, race and win chance, non-prize endings) predict
what happened, how much does each turn gain, and how do our predicted turn values compare with the
turns top players played. It is wired to run on the v11 agent's games once that agent exists.
**Success check.** On the daily data the run gives every metric below a number, or marks it as not
available and says why. It has 0 probe errors, and per-turn records are saved for later steps.

## What was built

No agent's play changes.

| Piece | What it does | Engine |
|---|---|---|
| `tools/daily_turns.py` | Newest `--days` daily datasets (one whole-day download each), top `--top-frac` episodes by `avg_score`, `--episodes` in total, rebuilt into the replay format (`games_from_env`); both seats are top players (no `a_seat`); prints the share of decisions with `search_begin_input` | No (Kaggle token) |
| `kaggle_env_match.games_from_env(keep_input=True)` | Keeps `search_begin_input` from Kaggle's log when present | — |
| `tools/turn_metrics.py` | Labels every turn of any replay folder (run_matches or daily); per-turn records and a summary JSON | No |
| `tools/turn_regret.py` | Gap to top players (daily games, generic rollouts) or turn regret (an agent's games, its own policy), plus the chain's simulated prediction for the move played | Yes |
| `tools/run_matches.py` | `--search-inputs` keeps positions for the probe; an agent's `LAST_PREDICTION` (its own chain: damage, ko, prizes, reply_prizes, win) is logged as `pred`; agents without `LAST_SEARCH` still get their search record | Playing |
| `scripts/turn_measure_daily.sh` | The daily run: daily_turns, then turn_regret, then turn_metrics | Railway |
| `scripts/turn_measure.sh` | The same for the v11 agent's games against the field decks (default `AGENTS="v11=agent"`); for when the v11 agent exists | Railway |
| `tests/test_turn_metrics.py` | Hand-built replays: damage, knockouts, prizes, tags; both-seat daily games and an agent's own chain; an episode rebuilt with its search input; split-half regret; the runner's capture | — |

## Definitions

- **Turn boards.** S_t = the board at the first decision of game turn t (the final board after the
  last turn). Turn t belongs to the first player when t is odd.
- **Damage** to the opponent in turn t = damage counters added on their Pokémon still in play + the
  remaining HP of each Pokémon that left play. **Knockouts** = their Pokémon that left play (by the
  engine's `serial`, else card id through `preEvolution`). A Pokémon returned to hand counts as a
  knockout; this is rare and accepted.
- **Prizes** this turn = the turn player's prize pile from S_t to S_{t+1}. **Reply prizes** = the
  opponent's from S_{t+1} to S_{t+2}. **2-turn prize difference** = ours − reply.
- **Win chance (judge).** One value model scores the player's own view at the start of turn t and at
  the start of their next turn, after the reply; a finished game scores 1, 0 or 0.5. **Turn gain** =
  V(t+2) − V(t). The default judge is v8's model, trained on the daily datasets extracted on 2026-12-15, so
  days published after that are held out for it. It judges in the terms of the players it was trained on (4.6).
- **Non-prize endings.** How games ended, and for each risk flag (bench empty at the end of the turn,
  deck ≤ 5) the share of flagged turns whose player later lost that way, against unflagged turns.
- **Gap to top players** (`turn_regret.py` on daily games). At each single pick of a sampled turn,
  up to 6 picks per turn, it covers the main phase, switch, promote, target and attach target. Every
  option, up to 10, is played in 16 sampled worlds. The rest of the turn and the reply are played by
  `agent/search_core.generic_choice`. Hidden cards come from the true lists. Each option is scored by
  the judge at the start of the player's next turn. Gap = the value of our best option minus the
  value of the move the top player made, split-half: the best option is chosen on half the worlds,
  and both are valued on the other half. A large gap means we disagree with a strong player, which
  usually points to a weak spot in our model. This needs `search_begin_input` in Kaggle's log;
  `daily_turns.py` reports whether it is there.
- **Turn regret** (the same probe on the v11 agent's games, with the agent's own policy for the rest
  of the turn): the largest decision regret in the turn. It is a lower bound on whole-turn regret.
- **Simulated chain prediction**: from the turn's first decision, the move actually played,
  averaged over the worlds. It gives damage, knockout chance, prizes, reply prizes and win chance,
  against the replay's outcomes.

## Section 6 metrics covered

| Loop link / metric | On daily top-player games | On the v11 agent's games |
|---|---|---|
| Turn gain | Yes (judge) | Yes |
| Gap to top players | Yes, if Kaggle's log has `search_begin_input` | — |
| Turn regret | — | Yes (lower bound) |
| Attack layer: predicted vs actual damage, knockouts | Simulated prediction | Simulated + the agent's own (`LAST_PREDICTION`) |
| Prizes layer: predicted vs actual, 2 turns | Simulated prediction | Simulated + own |
| Race / win chance: calibration, AUC per phase | Yes (judge) | Yes (judge + own) |
| Non-prize endings | Endings and risk-flag hit rates | Same |
| Turn -> attack (unused attack, energy, evolution, Supporter, bench room) | Yes | Yes |
| Read: walls (attacking for 0) | Yes | Yes |
| Intuition calls (gust with no attack, switch then no attack, empty bench) | Counts | Counts |
| Match (games 1-3, going first) | Yes | Yes |
| Observe -> measure (coverage per layer) | Yes | Yes |
| Read: deck, hidden cards, their reply | Step 3a builds and scores these on daily games | When the agent has them |

## First run: top players' games (2026-12-17)

Run `20261217-064319_31975f2c-7353-4f`, commit `100395d`, `./scripts/turn_measure_daily.sh` with its
defaults, exit 0. The script asked for 2 days of 200 episodes each. Kaggle didn't serve 2026-12-16 yet
(not found), so the data is 200 episodes from the 2026-12-15 dataset: the top 30% by avg_score,
1,402-1,508. That gives 499 games and 6,105 turns, both seats, with 0 episodes not done and 0 errors.
**100% of the 93,019 decisions carry `search_begin_input`**: the forward model can restart from top
players' positions. The probe covered 1,171 turns from 150 games in 24 minutes, with 0 games failed.
The judge was v8's value model; its training data was extracted on 2026-12-15, so this day is very
likely held out. The summary JSON is `reports/artifacts/turn_metrics_daily.json` in the run.

### What top players' turns look like (won games / lost games)

| Per turn | Won | Lost |
|---|---|---|
| Attacked | 80.2% | 60.3% |
| Knocked something out | 53.2% | 28.9% |
| Attacked for 0 | 2.3% | 3.1% |
| Damage dealt (mean) | 118 | 80 |
| Prizes taken / taken in the reply | 0.91 / 0.40 | 0.44 / 0.99 |
| 2-turn prize difference | +0.51 | −0.55 |
| Turn gain (judge win chance, start of turn to after the reply) | +0.076 | −0.083 |
| Gust with no attack | 0.6% | 3.7% |
| Switched the Active, no attack this turn or next | 0.9% | 3.6% |
| Bench empty at turn end | 0.3% | 2.2% |
| Ended with an attack available | 1.3% | 2.7% |
| Supporter left unplayed | 10.1% | 5.6% |
| Bench room with a Basic in hand | 27.9% | 28.3% |

These are counts on turns, and losing positions cause some of them. The "intuition" counts (gust with
no attack, switch then no attack, empty bench, unused attack) are 3-6 times as common in lost games.
They are leads for stage 1 scored tests, not rules. Leaving bench room is equally common in won and
lost games, so it is not a mistake signal for top players. They choose to go first every time and win
51.9% going first.

### Does each layer predict what happened?

- **Race / win chance (judge).** AUC 0.820 overall: 0.695 on turns 1-6, 0.885 on turns 7-12, 0.954 on
  turns 13+. It is well calibrated: 0.08 predicted → 0.11 won, 0.31 → 0.36, 0.50 → 0.52,
  0.69 → 0.68, 0.93 → 0.92, slightly pessimistic below 0.5. The early game remains the weak phase,
  as in v8 step 2.
- **Non-prize endings.** 94% of games end on prizes, 5.6% with no Pokémon in play and 0.4% by deck
  out. An empty bench at the end of a turn foresees an empty-board loss: 48.6% of those turns' players
  later lost that way, against 0.7% of other turns. Deck ≤ 5 barely does: 1.4% against 0.2%, with 2
  deck-outs in 499 games.
- **Attack and prizes (simulated chain).** This plays the move actually made, then generic rollouts
  for the rest of the turn and the reply, over 16 worlds. It is weak:
  - Damage MAE 51 against a mean of 100.
  - Knockout Brier 0.218. A constant guess at the 41.6% base rate scores 0.243, so the chain is only
    10% better than no model.
  - Prizes MAE 0.44 and reply prizes MAE 0.56, both on means of 0.68.
  - Win chance after the reply MAE 0.177 against the judge's value of what happened.
- **Gap to top players.** Our model's best option scores 0.106 of win chance above the move the top
  player made, and is more than 5 points above it on 64% of turns. The gap is the same in won and
  lost games (0.111 / 0.101), so it measures our model's error, not top players' mistakes. A real
  mistake would show more often in losses. The cause is structural: the move is valued with
  `generic_choice` playing the rest of the turn and the reply, so a top player's first move loses the
  follow-up it was planned for.

### What it means for the next steps

1. **The simulated chain is the weakest link** (step 3b). Knockout prediction barely beats a constant,
   and our turn valuation disagrees with strong players on two turns in three. The rollouts are the
   problem: the rest of our turn and the opponent's reply are played by a generic policy. Step 3a's move
   models for the rest of the turn and the reply, and step 4's whole-turn search, are what the gap and
   the chain errors should be re-measured on. Here the gap was 0.106, the knockout Brier 0.218 and the
   damage MAE 51. 2026-12-15 is inside step 3a's training window (12-02 to 12-15), so it can't be the
   comparison day. The baseline for comparison is 2026-12-16, 3a's test day: the same probe with generic
   rollouts on that day (`turn_measure_daily.sh` now defaults to `DATE=2026-12-16`; run queued after 3a's).
2. **The judge (direct win-chance model) is good enough to check the chain against**, except on turns
   1-6 (AUC 0.695). Inputs for the early game (hand contents, deck belief) remain the gap there (4.6).
3. **An empty bench at turn end** is the one strong non-prize risk signal: about half of those turns
   lead to the empty-board loss. The race layer should carry it.
4. The intuition counts that separate won from lost games give stage 1 scored tests their positions.
   Those tests are on top players' turns, so the tests compare our choice with theirs.

Limits: one day of data (2026-12-16 wasn't served yet); one judge, which judges in the terms of the
players it was trained on; a gap measured from one deviation with generic play after it.

## Baseline on the held-out day, 2026-12-16 (the comparison point for steps 3a and 4)

Run `20261217-103908_a02dd12d-f4ca-46`, commit `94036b0`, `./scripts/turn_measure_daily.sh` with its
defaults (`DATE=2026-12-16`), exit 0. 2026-12-16 is step 3a's test day, which its models never trained
on. The run read 200 of the day's 1,807 episodes (the top by avg_score, 1,394-1,527): 506 games, 6,456
turns, 0 errors, 100% of 94,290 decisions with `search_begin_input`. The probe covered 1,160 turns from
150 games in 25 minutes, with 0 games failed. Numbers are taken from the run's `turn_metrics_daily.json`.

| Metric | 2026-12-15 (first run) | **2026-12-16 (baseline)** |
|---|---|---|
| Judge AUC: all / turns 1-6 / 7-12 / 13+ | 0.820 / 0.695 / 0.885 / 0.954 | **0.823 / 0.700 / 0.884 / 0.940** |
| Judge calibration (predicted → won, lowest and highest bins) | 0.08 → 0.11, 0.93 → 0.92 | 0.08 → 0.11, 0.93 → 0.91 |
| Turn gain, won / lost games | +0.076 / −0.083 | +0.073 / −0.079 |
| Gap to top players: mean (won / lost), turns over 5 points | 0.106 (0.111 / 0.101), 64% | **0.110 (0.108 / 0.113), 65%** |
| Simulated chain: damage MAE (mean damage) | 51 (100) | **51 (96)** |
| Simulated chain: knockout Brier (constant guess) | 0.218 (0.243) | **0.220 (0.240)** |
| Simulated chain: prizes / reply prizes MAE | 0.44 / 0.56 | **0.46 / 0.59** |
| Simulated chain: win chance after the reply, MAE vs judge | 0.177 | **0.186** |
| Empty bench at turn end → later empty-board loss (other turns) | 48.6% (0.7%), 74 turns | 43.9% (0.6%), 57 turns |
| Deck ≤ 5 at turn end → later deck-out (other turns) | 1.4% (0.2%) | 7.2% (0.7%); 6 deck-outs in 506 games |
| Games ending on prizes / no Pokémon / deck out | 94.0% / 5.6% / 0.4% | 94.9% / 4.0% / 1.2% |

The two days agree on everything the step 1 findings rest on:
- The judge is calibrated and weak only early.
- The simulated chain with generic rollouts is barely better than a constant (knockout Brier 0.220
  against 0.240).
- The gap to top players does not separate won from lost games, so it measures our model's error.
- An empty bench at turn end is the strong non-prize warning.

The deck-low flag is more useful on 12-16 (7.2% against 0.7%) because that day had more deck-outs.

**Bar for steps 3a and 4** (the same probe on 2026-12-16, with their move models or search in place of
`generic_choice`): knockout Brier below 0.220 and damage MAE below 51; the gap to top players below
0.110 and, unlike today, larger in lost games than in won ones.

**How to run the comparison:** `MOVE_MODELS=<dir> ./scripts/turn_measure_daily.sh`. It runs
`turn_regret.py --move-models`, and step 3a's `tools/move_policy.py` plays both sides with their own deck's
model. The day, the 200 episodes, the 150 probed games, the turns and the hidden-card samples are the
same as the generic baseline; only the engine's own draws inside a search are not seeded. The two compare
turn by turn. The report is `turn_metrics_daily-top-move.json`.
