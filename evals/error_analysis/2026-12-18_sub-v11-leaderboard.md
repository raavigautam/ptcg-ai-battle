# sub-v11 on the leaderboard: first read of its losses (2026-12-18)

sub-v11 (ref 60040664, Mega Lopunny ex, policy ft-849 + whole-turn search + move models + deck belief,
chain without trained tables) after ~5 hours on the ladder. Owner: "analyse the losses and see if the agent
is acting as per the model in those turns", and look for v12 improvements.

Run `20261218-080532_65427dd7-84fd-43` (main @ `7844d36`): `kaggle_episodes.py 60040664`, `ladder_health.py`,
`policy_agreement.py --agent agent`, `analyze_losses.py`, `turn_metrics.py --value-agent agent`. Card-level
counts below come from the run's private viewer pages (read by Claude, not committed). Competition data
downloaded 2026-12-14.

## Did it run as built? Yes

- 74 episodes (73 public, 1 validation): **37–36 in matches**, 88–93 in games (48.6%). 0 errors, 0 timeouts,
  0 problem lines in our logs.
- Time: a game used ~240 s at most (time left ~350 s of 600 in the deciding game; the target is 240 s); slowest
  move 4.7 s.
- The policy played: our moves equal ft-849's top pick on **81.4%** of single picks (fallback 38.9%) and
  **95.4%** of multi-card picks (fallback 46.5%), the same in won and lost games (83.0% / 80.1%). The rest are
  search overrides: ~19% of single picks, against 46% in sub-v9.

## Results by opponent

| Opponent's main Pokémon ex | Games W–L | Win % |
|---|---|---|
| **Mega Lucario ex** | **8–20** | **29%** |
| Mega Abomasnow ex | 14–13 | 52% |
| Fezandipiti ex | 10–4 | 71% |
| No Pokémon ex | 12–2 | 86% |
| Teal Mask Ogerpon ex / Meowth ex | 5–7 | 42% |
| Teal Mask Ogerpon ex / Hydrapple ex | 7–5 | 58% |
| Dragapult ex / Fezandipiti ex | 3–7 | 30% |
| Mega Kangaskhan ex / Cornerstone Mask Ogerpon ex | 1–6 | 14% |
| Others (16 archetypes, 2–5 games each) | 28–29 | 49% |

Mega Lucario ex is the most played deck in the field (28.7% of seats in the
[meta report](../2026-12-16_meta-report.md)), and it is our worst matchup: 20 of 93 lost games, 12 of the
25 losses in which we took no prize. One read game (ep131003364 g0): two Lucario knockouts on Mega Lopunny
ex (3 prizes each) ended it on their turn 9 with our 5 prizes left. Whether Lopunny is weak to Fighting is
to be checked in the card data (Railway).

## How the losses end

- 75 of 93 on prizes, 10 with no Pokémon left in play, 8 by deck-out.
- **We took no prize in 25 of 93 lost games**; on average 2.17 before losing.
- Going first: 56.6% of games won; going second: 39.0%. The agent chose to go first every time it could.
- Per turn, lost vs won games (`turn_metrics`): attacked 59% vs 75%, knockout 21% vs 52%, attack for 0
  damage **16.7% vs 6.3%**, prizes taken 0.30 vs 0.75, prizes lost to the reply 0.77 vs 0.24.
- Ended a turn after a switch with no attack this turn or next: 5.2% vs 1.1%; gust and no attack: 7.5% vs 2.7%.
- **Empty bench at the end of our turn: 14 turns in lost games, 0 in won games**, and 80% of such turns lost
  that way later. In the "no Pokémon left" losses the agent repeatedly evolved Dunsparce, used the draw ability
  that shuffles the Pokémon back into the deck, promoted a bench Pokémon and did it again, ending with one
  Pokémon in play (e.g. ep131002504 g2 turn 11: bench 3 → 0 with 13 cards in hand). A lead, not yet a cause:
  that ability is used on 12–13% of turns in won and lost games alike; only 4 of the 14 empty-bench turns
  followed it.

## Is the agent acting on a sound model?

Kaggle's replays hold no move reasons or predictions, so the agent's own forecasts at each turn can't be read
from them. What can be checked:

- **The leaf the search maximises is badly overconfident.** sub-v11 shipped the chain without its trained
  tables, so its win chance is the value model alone (section 14 of [v11](../../docs/strategy/v11.md)). On these
  games that model said **96% when we went on to win 60%** (573 of 1,179 turn starts in that bin), 70% when we
  won 42%, 51% when we won 34%. AUC 0.72 overall, **0.63 on turns 1–6**. When most positions read 90%+, the
  search compares candidates on a flat, saturated score: it is acting on its model, but the model can't tell
  good turns from bad ones in this deck's games.
- The move models and the deck belief ran (stage 3 check in the submit run); whether their reads were right on
  these games needs the re-run below.

**Next measurement (built in this commit): `tools/model_replay.py`** re-runs the submitted agent on every one
of our recorded positions (episodes downloaded with `kaggle_episodes.py --keep-input`, so the search can start
from them), match by match so the belief builds as on Kaggle, and records per decision the move played, the
policy's pick, the re-run's pick, the whole-turn search's candidates and mean win chances, and at each turn the
chain's forecast (damage, knockout, prizes, their reply, win) joined with what happened. `tools/model_replay_view.py`
turns it into an interactive page ("Trainer Lab": fault cards with lift over won games, calibration, every turn's
forecast vs result, a turn-by-turn battle replay with each decision's search). Planned run:
`python tools/build_card_table.py && python tools/kaggle_episodes.py 60040664 --keep-input && python tools/model_replay.py replays/*kaggle-ladder-60040664 && python railway/upload_results.py checkpoint "$RUN_ID"`
(~1.5 h on 8 CPUs at full budget).

## The re-run: what the agent's own model said (run `20261218-082350_094c596c-6683-4d`)

`tools/model_replay.py` on commit `7a83a52`: all 77 matches so far (188 games, 13,837 of our decisions) fed to
`agent/` at full budget, ~1 h 40 min on 8 CPUs, 0 errors. Every decision had its search input. Seconds per decision:
mean 3.0, p95 5.1, max 7.9. Interactive page: Trainer Lab, private link printed by the run (valid 7 days).

**The re-run reproduces the games.** It picks the move played on Kaggle on 81% of main-step decisions, 86% of other
single picks and 93% of multi-card picks (the rest are near-ties in the sampled searches and the policy's ranking).

**The whole-turn search is a no-op on the ladder.** It was called on 98% of main-step decisions, then:

| Outcome of a turn search (12,732 calls) | Count |
|---|---|
| No world completed in its budget (median 3.3 s): the policy's move is played | **11,950 (94%)** |
| 1 world | 432 |
| 2+ worlds | 127 |
| One candidate only | 223 |

It changed the policy's move on **0.1%** of decisions. A world plays every candidate (up to ~10) to the end of our turn
with our policy and then the opponent's whole reply, and a world cut off by the deadline is dropped whole. Mega
Lopunny ex turns run to 30+ decisions, so one world costs more than the budget. With the search failing, its time is
gone and v9's 2-ply search doesn't run either. **sub-v11 played as ft-849's policy alone, spending ~3 s per decision
for nothing.** The stage 3 check (871 searches with leaves) was against `first` and `random`, whose games are short.

**The chain's forecasts at the start of each of our turns** (1,219 turns; fit-free chain, so win = value model):

| | Forecast | Happened | Brier |
|---|---|---|---|
| Win (all turns) | 0.67 | 0.45 | **0.280** (a constant 0.45 scores 0.248) |
| Win, lost games | 0.55 | 0 | 0.429 |
| Knockout this turn | 0.22 | 0.35 | 0.216 (constant 0.227) |
| Knockout, won games | 0.26 | 0.52 | |
| Prizes this turn | 0.32 | 0.50 | |
| Damage this turn | 34 | 68 | |
| Their reply's prizes | 0.67 | 0.54 | |

- The win forecast is worse than a constant. In lost games it stays above a coin flip on average.
- The attack layer under-forecasts our offence by about half (damage, prizes, knockouts in won games). It also
  misses walls: in ep130993807 g1 Fan Rotom attacked a Kyogre with 30 HP left seven turns in a row for 0 damage
  while the chain forecast a knockout at 82–92% and a win at 98–100%. That game was lost on prizes.
- Their reply is read about right in lost games (0.78 vs 0.78) and over-forecast in won games (0.53 vs 0.23).

## Leads for v12 (owner's call; each needs its test before code)

0. **Make the whole-turn search finish worlds** (it is the plan's centre and it did nothing on the ladder): cap a
   world's cost (fewer candidates, a step cap on our turn's completion and on the reply, score partial worlds on
   the candidates both finished), or spend more of the 600 s. Test harness ready: `model_replay.py` on these
   positions, bar = worlds completed per search (e.g. 3+ on 90% of main-step decisions) inside the time limit;
   then an A/B against the policy alone.
1. **Lucario matchup** (20 of 93 losses, the field's most played deck): check the weakness in the card data;
   then either a deck change aimed at it, or play that avoids giving 3-prize knockouts (non-ex attackers in
   front, bench Lopunny only when it can attack). Measure on Lucario games only.
2. **Train the leaf and the attack layer for our deck** (worse than a constant on win; damage at half): step 3b's chain tables and a value model on Mega Lopunny ex games
   (`scripts/chain_tables.sh`, agent half), judged by calibration per phase on held-out Lopunny games
   (bar: the 0.8–1.0 bin within 10 points of its forecast). The likeliest reason the search adds little.
3. **Going second** (39% vs 57%): the first-turn plan for the second seat.
4. **Empty bench / self-shuffle draw**: a saved-position test from ep131002504 g2 t11 (the agent should keep
   one Pokémon on the bench), then check that the trained leaf scores it, rather than a rule.
5. **Attacks for 0 damage** (16.7% of lost turns): read which attacker and target; walls or an energy-less
   attack.

The v12 doc is the transformer move model; these leads are not in it. Adding them is the owner's decision.
