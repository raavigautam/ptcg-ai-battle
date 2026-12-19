# V11.x strategy review and product scorecard

**Decision — preserve V11.3 and measure before changing search.** The goal is a higher
settled Kaggle rating. Track public best-of-three match wins while the rating settles.
Use individual games to explain losses and specific decisions to choose experiments.
The [V11.4 draft](v11.4.md) proposes experiments. No new agent has been evaluated.

## Latest public match results

Railway run `20261219-065200_0af82c09-5486-4e` on 2026-12-19 UTC,
commit `5dec39f`. Each submission has one additional validation episode
excluded here. Public matches had no draws. Match intervals are 95% Wilson.

| Version | Submission | Matches W–L | Win rate (interval) | Games W–L | Added matches W–L since Dec 18 |
|---|---|---:|---:|---:|---:|
| V11.3 | 60086775 | 32–41 | 43.8% (33.0–55.2) | 78–96 | 32–41 (first snapshot) |
| V11.2 | 60076607 | 42–51 | 45.2% (35.4–55.3) | 103–119 | 19–23 |
| V11.1 | 60057220 | 53–60 | 46.9% (38.0–56.1) | 126–140 | 13–13 |

Railway stored 669 game replays, including 662 public games and seven validation games.
All 282 episodes ended DONE for both agents with no health flags.

All 138 previously counted V11.1 and V11.2 public episode IDs were present.
The observed differences are too small to establish which version is stronger.
The [V11.3 audit](../../evals/error_analysis/2026-12-19_sub-v11.3-audit.md) covers 96 losses and three priority decisions for simulator checks.

## Historical comparison

These are historical snapshots from Railway production `eval-runs`, 2026-12-18 UTC.
Each row uses the submission that **played** the matches, even when a different
agent later replayed them. The intervals are approximate 95% Wilson intervals for
match wins. Repeated opponents and changing matchmaking can add uncertainty.

| Played by | Kaggle ref | Public matches W–L | Win rate (95% interval) | Public games W–L | Seat 0 / seat 1 match wins | Settled rating |
|---|---|---:|---:|---:|---:|---|
| [V11](../../evals/error_analysis/2026-12-18_sub-v11-leaderboard.md) | 60040664 | 37–36 | 50.7% (39.5–61.8) | 88–91 | 22/40 · 15/33 | Unverified |
| [V11.1](../../evals/error_analysis/2026-12-18_sub-v11.1-leaderboard.md) | 60057220 | 40–47 | 46.0% (35.9–56.4) | 94–109 | 17/40 · 23/47 | Unverified |
| [V11.2](../../evals/error_analysis/2026-12-18_sub-v11.2-leaderboard.md) | 60076607 | 23–28 | 45.1% (32.3–58.6) | 54–66 | 13/27 · 10/24 | Unverified |
| [V11.3](v11.3.md) | 60086775 | Awaiting episodes | — | — | — | Unverified |

**Verdict — inconclusive.** These samples cannot establish an improvement or decline.
V11.2's first 28 matches were 9–19. Its next 23 were 14–9. The same submission
moved from 32.1% to 45.1% cumulatively. Never add overlapping snapshots.
Seat determines who chooses the starting player in each game. Record actual
starting order separately. V11.3's 5–1 and 3–0 against starter bots are smoke tests.

**Reproduction.** In each run's console output from [kaggle_episodes.py](../../tools/kaggle_episodes.py),
count unique PUBLIC episode IDs with DONE status and a known seat and result.
Check the totals against the ladder summary. All 211 matches were decisive.
Sum the our-seat game scores separately. Exclude each validation episode.
This explains V11's 88–93 including validation versus 88–91 here.

| Submission | Railway run | UTC log window |
|---|---|---|
| V11 | `20261218-080532_65427dd7-84fd-43` | 08:05–08:19 |
| V11.1 | `20261218-195308_e3c06805-b2c9-4b` | 19:53–20:10 |
| V11.2 | `20261218-231108_d6e1c99a-89f7-42` | 23:10–23:25 |
| V11.3 | `20261219-003240_49124ea1-45c6-45` | Dec 19, submitted pending at exit |

## What to show for every version

The [original metric plan](v11.md#6-metrics) has broad coverage. Separate the
following questions in each report. Keep the first view short. Show baseline,
current value, change, denominator, date, evidence source and uncertainty.
Leave unavailable values blank with a reason. Never combine them into a health score.

| Question | Product measure | What to do with it |
|---|---|---|
| Are we stronger? | Kaggle rating with timestamp and match count. Public wins / completed public matches including draws, W/L/D and 95% interval | Compare mature snapshots against the frozen baseline. Show opponent mix and both seats. Record platform failures separately and retain scored forfeits. |
| Is it safe to play? | Matches with errors, invalid moves or timeouts / attempted matches. Fallback count where instrumented. Game time p95 and maximum | Investigate any failure. Keep the 300 s stage-3 maximum and 600 s engine limit separate. Missing telemetry means unknown. |
| How do we lose? | Lost games by prize finish, empty board, deck-out and other. Zero-prize losses / lost games | Open the games behind the largest group. Separate how the game ended from the first avoidable mistake. |
| Where did a decision fail? | Reviewed games with each primary cause / reviewed losses, including unknown. Missed forced wins / verified opportunities across wins and losses | Inspect the first consequential decision. Save a position test for each confirmed failure. |
| Did search help? | Paired match win rate of search versus the same policy alone, margin and SPRT verdict | Use for causal evidence under the tested opponent pool. Show override frequency separately as usage. |
| Can we trust forecasts? | KO and game-win Brier scores, reliability by phase, observed minus predicted reply prizes and mean absolute error | Show eligible and scored turns, missing reasons and examples. Compare with a constant rate estimated on separate data. |
| Can we trust the sample? | Replays recovered / expected, decisions with search input / eligible, labelled forecasts / eligible | Explain exclusions before interpreting a change. Display partial results as provisional. |

For forecasts, use one first-main observation per eligible own turn. Brier is
mean squared probability error, lower is better. Show how often 70% forecasts
win. Report early, middle and late separately (turns 1–6, 7–12, 13+).
For uncertainty resample whole matches, keeping their games and turns together.
For lineup comparisons also report a common opponent mix where both samples
have coverage. Show the uncovered share. Do not infer strength from raw game
rates across different opponent pools.

## Can a user trace a decision?

[Trainer Desk](../../tools/review/README.md) connects public match scores to recorded decisions and private expert annotations.

Proposed report path — submission → matchup → match → game → turn → decision.
Label every item **observed**, **rerun** or **simulated alternative**. Retain
the engine-visible position, legal action names, action played, policy default,
candidates, evaluated pairs, chosen line, expected result, actual result and
review verdict when available. Keep private replay links and licensed data out of Git.

**Example from the V11.2 log above.** Episode 131076783, game 1, turn 12,
using the log's numbering. The recorded player did not attack, dealt zero damage
and conceded one prize on the reply. V11.3's rerun reported a 100% KO forecast.
Action agreement and the original player's reasoning are unknown for this example.
Verdict **unresolved**. Check the recorded action, later choices, terminal samples
and removals before calling this a missed KO. A rerun cannot recover the original
random draws or prove what the deployed search considered.

## Metric audit

| Existing signal | Assessment and required interpretation |
|---|---|
| [Turn outcomes](../../tools/turn_metrics.py) | Useful for triage. A vanished Pokémon can have returned to hand. Check KO events and prize changes. Zero damage, an empty bench or unused energy can be intentional. Keep draws separate from losses. |
| [Model replay](../../tools/model_replay.py) | V11.3 matched 72.3% of 6,152 V11.2 main decisions. Split agreement and divergence. Even a matched first move can lead to a different continuation. Prefer predictions captured during actual play for calibration. |
| [Search](../../agent/turn_search.py) and [chain](../../agent/chain.py) | Terminal search leaves return win only. Per-field means omit missing KO and prize values. The chain measures disappearance through the reply while the label ends at our turn. Align boundaries, count missing values and distinguish no reply from a zero-prize reply. |
| Search coverage | 92.5% with two pairs refers to any alternative. Report the finalist's paired sample size, partial worlds, reply cap hits and fallback reasons. The 25.3% override rate measures activity. |
| [Turn regret](../../tools/turn_regret.py) | Split samples help reduce selection bias. The probe uses true deck lists, sampled single decisions and a model judge. Use it to nominate reviews. It cannot establish full-turn regret or the actual cost of a move. |
| [Field pilots](v11.md#12-step-0-as-built) | Historical matchup error 0.386 and rank correlation −0.01 on 12 of 28 pairs miss the ≥0.8 correlation bar. Keep field scores exploratory until recalibrated. |
| Move agreement and AUC | Useful model checks. Imitation can reproduce mistakes. AUC measures ranking and can look strong on obvious late positions even when predicted probabilities are wrong. |

The 815-turn historical rerun predicted KO 0.48 versus 0.32 observed and
reply prizes 0.34 versus 0.57. The often quoted 0.44 versus 0.89 applies
only to losing games. Outcome-based slices select bad surprises. Use the
full eligible sample for calibration and loss slices for diagnosis.

## What Kaggle can answer

| Open question | Evidence available from actual submissions | What remains to establish |
|---|---|---|
| Does search help? | Recorded actions and results, rerun agreement and differences by position | Same policy with search enabled and disabled on paired seeds with seats swapped. Historical version differences also change weights and opponents. |
| Were winning moves considered? | Reconstruct legal options and verify forced wins from saved search inputs | Capture candidate lists in a rerun. Original inclusion needs original telemetry. Distinguish omitted, misranked and abandoned plans. |
| Does search exploit future draws? | Real positions provide visible histories and hidden-card constraints | Vary only unseen suffixes. Compare choices at identical information before revelation, with fixed sampling budgets. Test legal adaptation after disclosure. |
| Is Lopunny limiting us? | Public matchup records plus daily field shares and comparable pilots | Compare deck-specific agents under equal compute against the same field. Control for player strength, starting order and deck selection. |
| Where do top players do better? | Match daily positions by archetype, phase and starting order. Compare first attack, first prize, recovery after KO and conversion | Review divergent lines with independent rollouts. Strong-player choices alone are not ground truth. |

For 60086775 follow [the episode workflow](../architecture.md#65-reading-leaderboard-games)
with saved search inputs after Railway approval. Check health, review at least
50 lost games, include matched wins, give each loss one primary cause plus
secondary tags, and publish counts and representative positions. Keep validation,
public ladder, daily data and offline matches separate. Freeze a later test set
before tuning. The [submission register](../../evals/submissions.md) identifies each build.

## Strategy audit against V11.3

Baseline `084241a` matches the agent tree at `5dec39f`. Read the
[original plan](v11.md) with the [V11.1](v11.1.md), [V11.2](v11.2.md)
and [V11.3](v11.3.md) amendments. The following are code observations.
Their effect on ladder performance remains unmeasured.

| Area | Implemented | Gap to investigate |
|---|---|---|
| Opponent knowledge | [Deck belief](../../agent/deck_belief.py) carries evidence across games. Deck-specific policies simulate replies. | No explicit matchup-based opening strategy. GO_FIRST is the fallback. [Hidden-card sampling](../../agent/v11_core.py) lacks persistent deductions about prizes from earlier deck inspections. |
| Attack and race | Trained wall, attack, prize, race and win models. Ability flag exists in [card table](../../tools/build_card_table.py). | Matrix needs cover attach, switch, retreat and gust. Evolution, bench damage and ability combinations need simulator checks. Prize difference explains a line but selection uses win. |
| Action representation | [Encoder](../../agent/v11_features.py) has card attributes, option effects and hand categories. | Attack effects use the Active's best payable attack for each option. Test two attacks where only one KOs. The simulator still executes the selected attack. Hand categories can hide distinct resource combinations. |
| Candidate selection | Four policy-led single choices plus attacks and end turn at main. Wide search branches at most twice after the root, width two. Replans each decision. | A low-ranked search, evolution or switch can disappear before scoring. Multi-pick sets mostly vary count. Test explicit legal lethal, defensive and next-attacker sequences. |
| Search quality | Paired comparison to default, per-world end-position cache and timed search. | Maximizing continuations separately per hidden world can choose incompatible plans before draws. Fresh confirmation addresses winner selection bias only. Test shared decisions for identical visible histories separately. |
| Opponent strength | Greedy, conditional KO-directed and sampled replies. Lowest win estimate wins the comparison. | Separate expected replies from dangerous plausible replies. At 40 opponent decisions the rollout can stop mid-turn. [Value training](../../tools/train_v11_value.py) samples first decisions of turns. Measure cap frequency and error. |
| Compute | [Clock](../../agent/main.py) targets 240 seconds, caps each search at six and stops starting searches at 420. | Width responds to timing. Time per decision largely follows remaining budget and expected search count. Test reallocating time to consequential turns only after profiling. |
| Evaluation and learning | Replay analysis, model tests, training scripts and archive checks exist. | [Production training](../../scripts/build_v11_2.sh) uses all episode halves and no deck holdout. Rebuild independent tests. Tactical V11 regression coverage, calibrated pilots, daily retraining and V11 self-play remain incomplete. |

### Experiment order

1. **V11.4** — repair measurement first. Follow the [draft](v11.4.md) for
   independent confirmation and hidden-information experiments. Compare the
   frozen policy alone with V11.3 search before increasing search complexity.
2. **Possible V11.5** — if verified wins never enter search, generate legal
   goal-driven lines. If the winning line was evaluated and rejected, first
   investigate scoring. If abandoned, inspect later replanning.
3. **Possible V11.6** — if losses cluster around resource or matchup choices,
   test prize deductions, next-attacker readiness, defensive plans and opening
   order. Keep deck changes in a separate experiment.
4. **[V12](v12.md)** remains a representation experiment. The [notebook record](../../evals/2026-12-17_v12-stage1-2.md)
   documents preparation. Compare against the shipped encoder on identical
   untouched data and CPU budgets. Measure candidate recall, worlds completed
   and match wins alongside top-1 accuracy. A larger policy cannot resolve
   hidden-information errors by itself.

Use the [repository gates](../../CLAUDE.md#eval-setup) in order. Saved positions,
paired SPRT, archive safety, field checks and finally settled ladder results.
No single diagnostic authorizes promotion.

### Research behind these choices

[Information Set MCTS](https://doi.org/10.1109/TCIAIG.2012.2200894) motivates
sharing choices across indistinguishable worlds. [Re-determinizing IS-MCTS](https://arxiv.org/abs/1902.06075)
studies leakage into simulated players. [PIMC research](https://doi.org/10.1609/aaai.v24i1.7562)
also shows why keeping the simpler baseline matters. [Hearthstone research](https://doi.org/10.1109/CIG.2018.8490368)
supports testing learned search guidance. [ReBeL](https://arxiv.org/abs/2007.13544)
and [DouZero](https://arxiv.org/abs/2106.06135) motivate longer-term belief
and action-value experiments. These results come from different games.
None establishes the best approach for this competition.
