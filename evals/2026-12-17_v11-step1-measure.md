# v11 step 1: the measurement layer (built; first run pending)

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

## Run (pending)

`./scripts/turn_measure_daily.sh` on Railway, started by the coordinator. It reads the newest 2
daily datasets, 400 top episodes (about 1,000 games), and probes 150 games with turn_regret.
Estimate: download and rebuild ~5 minutes; turn_metrics a minute or two; turn_regret up to 1.2M
generic rollouts, roughly 10-30 minutes on 8 CPUs, only if the search input is present. Results go
here and into section 6.
