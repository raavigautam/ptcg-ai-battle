# v11 step 1: the measurement layer (built; first run pending)

[Strategy](../docs/strategy/v11.md), sections 6 and 8 step 1. Branch `claude/v11-step1-measure`.

**Goal.** Show where v8 and v9 lose turns before anything new is built: every turn of every game
gets its outcome per layer of the chain (attack, prizes, race, non-prize endings), the agent's
prediction where it made one, turn gain, turn regret, and as many of section 6's loop-link metrics
as the current agents allow.
**Success check.** The run below produces, for v8 and v9 against the field decks, a report where
every section 6 per-turn metric has a number or is marked "not available until step N", with
0 errors in the probe, and per-turn records saved for later steps to join against.

## What was built

No agent's play changes (principle 1: no rules; measurement only).

| Piece | What it does | Engine |
|---|---|---|
| `tools/run_matches.py --search-inputs` | Keeps each decision's `search_begin_input` in the replay, so positions can be searched again offline | Playing |
| `tools/run_matches.py` search capture | Agents without `LAST_SEARCH` (v7, v8) now also get their search record (`search`: candidates, mean leaf score per candidate, base and chosen move) in the replay, captured from `search_core.log_search`. v8's replays carried none before | Playing |
| `tools/turn_metrics.py` | Reads replays, labels every turn, reports per agent (all / won / lost games); per-turn records to `logs/turn_metrics/turns.jsonl.gz`, summary JSON | No |
| `tools/turn_regret.py` | Turn regret and the chain's simulated predictions at sampled turns, from recorded positions | Yes (Railway) |
| `scripts/turn_measure.sh` | Plays each agent against the field decks with `--search-inputs`, then the probe and the reader | Railway |
| `tests/test_turn_metrics.py` | Hand-built replays: damage, knockouts, prizes, tags, search prediction; split-half regret; the runner's capture | — |

## Definitions

All from the replay alone unless marked.

- **Turn boards.** S_t = the board at the first decision of game turn t (the final board after the
  last turn). Turn t belongs to the first player when t is odd.
- **Damage** to the opponent in turn t = damage counters added on their Pokémon still in play +
  the remaining HP of each Pokémon that left play. **Knockouts** = their Pokémon that left play
  (matched by the engine's `serial`, else by card id through `preEvolution`). A Pokémon returned to
  hand would count as a knockout; rare, accepted.
- **Prizes** this turn = the player's prize pile from S_t to S_{t+1}; **reply prizes** = the
  opponent's from S_{t+1} to S_{t+2}; **2-turn prize difference** = ours − reply.
- **Win chance (judge).** One value model (default v8's, `--value-agent`) scores the player's own
  view at the start of turn t and at the start of their next turn (t+2, after the reply); a
  finished game scores 1 / 0 / 0.5. **Turn gain** = V(t+2) − V(t). Using one judge for every agent
  keeps the comparison fair; it judges in the terms of the players it was trained on (section 4.6,
  limits).
- **The agent's own prediction.** v8 and v9 make one: the 2-ply search scores each candidate at
  the start of our next turn, (V − 0.5) × 2,000 on the agent's own value model. The last search of
  the turn, for the move it chose, converts back to P(win) and is compared with the judge's value
  of what happened (same model for v8 and v9: their `value_weights.npz` are the same file).
- **Turn regret** (`turn_regret.py`). At each single-pick decision of a sampled turn (main phase,
  switch, promote, target, attach target, as the agents search; up to 6 per turn), each option (up
  to 10) is played in 16 sampled worlds: the rest of our turn by the agent's own policy without
  search (v9: policy prior; v8: v6's rules with fresh per-game memory), the reply by
  `generic_choice`, scored by the judge at the start of our next turn. Hidden cards come from the
  true decklists, so the number is about planning, not reading. Decision regret is split-half (the
  best option chosen on half the worlds, it and the played move valued on the other half), so the
  maximum of noisy means doesn't pass for regret. **Turn regret = the largest decision regret in
  the turn**: a lower bound on whole-turn regret (one deviation, then the agent's own play).
- **Chain predictions (simulated)**, from the turn's first decision with the move actually played:
  mean damage, knockout chance, prizes this turn, reply prizes, P(win) after the reply, against the
  replay's outcomes.

## Section 6 metrics: what step 1 measures for v8 and v9

| Loop link / metric | Measured by | For v8 / v9 |
|---|---|---|
| Turn gain (win chance; also 2-turn prize difference) | `turn_metrics` | Yes |
| Turn regret | `turn_regret` (sampled turns) | Yes, lower bound |
| Expected vs actual prizes, this turn and next | `turn_regret` chain prediction vs replay | Simulated prediction only: neither agent predicts prizes itself |
| Attack layer: predicted vs actual damage, knockouts | `turn_regret` chain prediction vs replay | Simulated only |
| Race / win chance: calibration, AUC per phase | `turn_metrics` (judge) | Yes |
| Agreement with the direct model | Agent's search prediction vs the judge after the reply | Yes where the agent searched (v8 and v9 searches) |
| Non-prize endings | How games ended; turns ending with our bench empty or deck ≤ 5 | Counts; no prediction (none made) |
| Read: deck | The agent's top prior deck by overlap with cards seen (carried over a match) vs the prior deck closest to the true list; share of the true 60 cards guessed; turn 2, 4, end | Yes |
| Read: hidden cards | — | Not available: both agents draw hidden cards uniformly from the list (step 3a) |
| Read: their reply | The agents' opponent model (`generic_choice`) vs the opponent's actual main-phase picks, top-1 | Yes |
| Read: walls | Turns attacking for 0 | Yes |
| Turn -> attack | Attack available, not used; attach, evolution, Supporter left; bench room with a Basic in hand (needs the card table) | Yes |
| Intuition calls | Gust with no attack; switching the Active and not attacking this turn or next; bench empty at turn end | Counts (the win-chance cost per call comes from regret at those turns) |
| Match | Game 1 / 2 / 3 win rates; win rate going first vs second; share choosing to go first | Yes |
| Observe -> measure | Share of turns with each prediction logged | Yes: outcomes 100%, the agents' own win-chance prediction only on searched turns, attack and prize predictions 0% (the gap step 3b fills) |
| Gap to top players on daily-data positions | — | Not yet: needs daily-data positions with `search_begin_input`, which Kaggle replays don't carry; a later pass (step 3a's data) |
| Measure -> learn, Learn -> submit | — | Later steps |

## Run (pending)

`scripts/turn_measure.sh` on Railway, started by the coordinator: v8 and v9, 6 paired matches
against each field deck (`decks/meta`, search pilot, scale 0.3, as step 0), regret on 60 games per
agent. Results go here and into section 6 of the strategy doc.

Cost estimate: the matches are about a twelfth of step 0's calibration (2 agents of 11, 6 matches
of 12), so ~10-15 minutes on 8 CPUs; the regret probe ~10 rollouts × 16 worlds per decision, up to
36 decisions per game, 120 games, roughly 20-40 minutes (rollout cost is the unknown; the probe
prints progress every 5%).
