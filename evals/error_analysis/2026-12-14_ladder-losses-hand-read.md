# Ladder losses, read by hand: sub-v1 and sub-v2 (2026-12-14)

This is step 2 of the manager review
([record](../../docs/gemini/2026-12-14_134831_manager-review_gemini-4-hydrogen.md)): read
50+ lost leaderboard games ourselves, tag them, count the tags, check each pattern against
wins, and turn the confirmed bugs into saved-position tests. It follows the
[ladder check](2026-12-14_sub-v1-v2-ladder-check.md).

**Data.** 276 leaderboard games from run `20261214-124057_c82e1406-321f-41`, with
validation self-play left out:

| Submission | Agent | Games | Won–lost |
|---|---|---|---|
| sub-v1 | agent v2, deck with Mega Kangaskhan ex | 167 | 74–93 |
| sub-v2 | agent v3, v3 deck: no Kangaskhan, adds Meowth ex | 109 | 45–64 |

**Method.**
- I read 50 losses turn by turn from the replay viewer's data: 25 per submission, sampled
  evenly across opponents. Each got free-text tags, which were then grouped.
- Each pattern was then counted in every game, wins and losses, with a script over the
  same data. A pattern only counts as a cause if it is much more common in losses.
- Tags and the scripts are session scratch. The game ids below let anyone reopen a game in
  the viewer.

## Result: we give away 3 prizes by putting an unready Mega ex in the Active spot

Mega ex Pokémon give up 3 prizes when knocked out. The most frequent and most costly loss
in both submissions is one of ours sitting in the Active spot without enough energy to
attack, and being knocked out there.
- **sub-v1:** it is Mega Kangaskhan ex.
- **sub-v2:** Kangaskhan is out of the deck, and Mega Skarmory ex took its place.

| | sub-v1 (Kangaskhan) | sub-v2 (Skarmory) |
|---|---|---|
| Hand-read losses with a 3-prize KO on that Pokémon | 14 of 25 | 13 of 25 |
| … where we put it there: promoted, or opened over another Basic | 10 | 11 |
| … where the opponent forced it there (Boss's Orders) | 2 | 2 |
| … where it was the only Basic at setup | 2 | 0 |
| Games where we gave up any 3-prize KO, wins vs losses (all games) | 28% vs 54% | 16% vs 48% |
| Promotions picking it, wins vs losses (all games, only when there was a choice) | 23 of 82 (28%) vs 53 of 151 (35%) | 3 of 43 (7%) vs 21 of 111 (19%) |
| Skarmory KO'd for 3 after we promoted it, wins vs losses (all games) | — | 0 of 45 vs 15 of 64 |

Of the 13 sub-v2 games, 7 ended with us 3 or fewer prizes behind: those 3 prizes were
the margin. Examples (sub-v2):
- `ep130555279_g0` and `ep130555590_g1`: promoted, lost by 1 prize.
- `ep130561760_g0` and `ep130562071_g0`: gusted from the bench, lost by 1 prize.

**Why (code).** `promote_value` in `agent/main.py` ranks bench Pokémon for promotion:

| Pokémon, unready | Value in v2 (sub-v1) | Value in v3 (sub-v2) |
|---|---|---|
| Kangaskhan | 60 | 12 or 4 (`kanga_promote`) |
| Metagross ex | 55 | 8 (`gross_promote`) |
| Skarmory | 45 | 45 |
| Genesect | 40 | 40 |
| Metang | 15 | 15 |
| Beldum | 5 | 5 |
| Latias | 3–8 | 3–8 |

- In v2, an unready Kangaskhan beat everything.
- v3 fixed Kangaskhan but dropped unready Metagross ex to 8 and left Skarmory at 45. The
  3-prize, unready Skarmory is now the top pick whenever nothing can attack. That is
  exactly the position after one of our attackers is knocked out.
- So the v3 rule moved the bug from one Mega to the other rather than removing it.

`ep130554964_g0` T6 is the clearest case: Skarmory ex (0 energy) was promoted over
Metagross ex (2 energy, one attach from attacking), then knocked out for 3.

## Other tags (50 hand-read losses)

Counts overlap: one game can carry several tags.

| Tag | sub-v1 | sub-v2 | Note |
|---|---|---|---|
| 3-prize KO on an unready Mega that we put Active | 10 | 11 | Above |
| Outpaced by one-hit KOs, no clear mistake (Lucario, Abomasnow, Ogerpon, Starmie) | 9 | 8 | Several were close races. Matchup, not a single move |
| Crustle wall: our ex attackers do 0 | 5 | 2 | v3's Boss-around-Crustle rule is in sub-v2; sub-v2 is 3–2 vs Crustle in all games, sub-v1 0–6 |
| Alakazam (hand-size damage) | 3 | 3 | Judge rarely in hand when the opponent's hand is big. Wins hold Judge against 10+ cards about as rarely (4% vs 8%) |
| Brick or thin bench: one Basic, nothing to promote | 4 | 3 | Includes one turn-3 knockout of a lone Beldum (`ep130563945_g1`) |
| Active ends turns without attacking while energy goes to the bench | 0 | 5 | `skipped_attack` is 3% of sub-v2 losses and 0% of wins. Small, worth a look after the promotion fix |
| Meowth ex (no rules entry) | — | 3 | Opened over Beldum (`ep130559280_g0`); promoted (`ep130563008_g1`); attacked as our only Pokémon and lost on the spot (`ep130560830_g0`) |
| Ultra Ball discarded a key card (Judge, Metagross ex, Genesect ex) | 1 | 4 | Wins not counted yet; a lead only |
| Opponent's Boss's Orders on a benched Mega | 2 | 2 | Partly the same problem: a Mega benched and unready is a 3-prize target |

**Not causes** (as common in wins, from the [ladder check](2026-12-14_sub-v1-v2-ladder-check.md)):
- going first or second: 42% vs 44% games won;
- opening Skarmory: 12 losses vs 8 wins;
- an unready Kangaskhan *opening* Active in sub-v1: 62% of losses vs 58% of wins.

The cost comes when we choose it later, at promotion.

## Fixes proposed (one at a time, each behind `AGENT_OFF`, A/B'd alone vs v2)

1. **Promotion never picks an unready Mega ex** (Kangaskhan, Skarmory, Metagross ex) when
   any other Pokémon is on the bench. Among unready Pokémon, rank Metagross ex by energy
   still missing, ahead of single-prize Pokémon.
   - Expected effect: removes most of the 21 hand-read 3-prize giveaways.
   - Success check: the two promotion tests below pass, the A/B vs v2 does not lose, and
     the ladder's "gave a 3-prize KO" rate falls toward the wins' rate.
2. **Meowth ex gets a `POKEMON` entry**, and the agent never takes an attack that leaves
   us with no Pokémon in play. Or drop Meowth ex from the deck; that is a deck decision
   for the owner.
3. **Bench pressure against Boss's Orders:** don't bench a second Mega ex we can't power
   soon. Lower priority: 4 games.
4. **Later, after 1–3:**
   - an attack-or-pivot check for an Active that ends turns idle;
   - Ultra Ball discards (count them in wins first).

## Fix 1 implemented: `mega_promote` (A/B pending)

`promote_value` now gives any 3-prize Pokémon (the last field of `POKEMON`) that can't
attack a value of -50, below every other bench Pokémon, so it goes Active only when it is
alone. `AGENT_OFF=mega_promote` restores the old values for A/B; the switch is in
`scripts/rule_buildup.sh`. The two Skarmory tests now pass. New tests cover the same class
for Kangaskhan (`ep130544527_g1` T4), that a powered Skarmory is still promoted, and that the
switch restores the old choice. Stage 2 (`RULES=mega_promote ./scripts/rule_buildup.sh` vs
v2) and the stage 4 ladder still have to run.

**Stage 2 result** (run `20261214-155846_566872b8-be15-40`, commit `b7e4db3`, 2000 BO3
matches each vs `agents/v2`, 0 errors, 0 fallbacks, under 11 ms per move at worst):

| Rules on | Win rate vs v2 |
|---|---|
| none | 49.9% ± 2.2% |
| `mega_promote` alone | 46.6% ± 2.2% |
| all v3 rules | 46.0% ± 2.2% |
| all v3 rules except `mega_promote` | 46.0% ± 2.2% |

- Alone, the rule loses about 3 points to v2. The gap is just past the 95% noise for a
  difference of two runs (about ±3.1). On top of the other v3 rules it changes nothing.
- A likely reason: v2's attackers rarely knock out a 260-HP Skarmory ex in one hit, so an
  unready Skarmory is a fair wall against v2 but a 3-prize gift against the ladder's
  one-hit-KO decks. The v2 A/B can't see the ladder's damage, the same limit noted for v3's
  matchup rules ([v3 record](../2026-12-14_v3-run.md)). This reason is a guess and hasn't
  been checked in games.
- By the project rule (a rule stays only if it doesn't lose to v2 alone), it fails stage 2
  as written. Options for the owner:
  1. Keep it as a matchup rule judged by the leaderboard, as for v3's matchup rules.
  2. Narrow it to fire only when the opponent's Active can knock our Mega out. That needs a
     damage forecast the agent doesn't have yet.
  3. Drop it.


## Fix 1b: `mega_pivot` (owner's question: are we using Latias ex's free retreat?)

The agent does model Skyliner (`retreat_cost` is 0 for our Basics with Latias ex in play),
but `score_retreat` only retreated into a *ready* attacker, plus a Kangaskhan-only shield
pivot. Every time we promoted the Mega and it was still Active on our next turn (all games):

| | Times | Latias in play | Retreat offered | We retreated |
|---|---|---|---|---|
| sub-v1 Kangaskhan, wins | 23 | 20 | 23 | 20 |
| sub-v1 Kangaskhan, losses | 53 | 42 | 49 | 21 |
| sub-v2 Skarmory, wins | 3 | 1 | 3 | 1 |
| sub-v2 Skarmory, losses | 21 | 11 | 21 | 0 |

So the costly step was staying Active, not the promotion itself (a 260-HP Skarmory often
survives one hit). `mega_pivot` extends the Kangaskhan pivot to every 3-prize Pokémon:
if it can't attack this turn and retreat is free, retreat into a ready attacker or a
non-Beldum shield worth fewer than 3 prizes. Tests: `test_unready_skarmory_retreats_into_a_shield`
(`ep130554964_g0` T7), one energy short stays to attach, no pivot into a lone Beldum,
switch off restores staying. A/B below.

**Stage 2 result** (run `20261214-162335_3d6a2f02-4bdd-41`, commit `81691a0`, 2000 BO3
matches each vs `agents/v2`, 0 errors, 0 fallbacks, under 11 ms per move at worst). The
first run's numbers are repeated for comparison: the same setup moved by up to 2 points
between the runs, so single gaps under ~3 points are noise.

| Rules on | This run | First run (`b7e4db3`) |
|---|---|---|
| none | 47.9% | 49.9% |
| `mega_promote` alone | 46.0% | 46.6% |
| `mega_pivot` alone | 47.1% | — |
| `mega_promote` + `mega_pivot` only | 45.9% | — |
| all v3 rules + both | 43.9% | 46.0% (pivot not built) |
| all v3 rules + `mega_pivot` | 47.6% | — |
| all v3 rules, neither (= v3) | 47.7% | 46.0% |

All ± 2.2% (95%).

- **`mega_pivot`** doesn't lose to v2, alone (47.1% vs 47.9%) or on top of v3 (47.6% vs
  47.7%). That passes stage 2. Its benefit is meant for the ladder's one-hit-KO decks,
  which the v2 A/B can't show.
- **`mega_promote`** loses in every comparison:
  - alone vs none: −2.6 points pooled over both runs;
  - with all rules on: −3.7 points (43.9% vs 47.6%).

  It fails stage 2. The pivot also covers its case: Skarmory can be promoted as a
  260-HP wall, then retreated for free on our turn.

**Decision (owner, 2026-12-14): keep `mega_pivot`, drop `mega_promote`.** The
promotion code and its switch were removed, along with its four tests: the two Skarmory
promotion positions, the Kangaskhan one, and the switch test. Promoting Skarmory is now
allowed again, and the pivot retreats it on our turn. Next: the stage 3 Kaggle environment
check and the stage 4 ladder for v3 + `mega_pivot` before any submission.

## Saved-position tests

`tests/test_positions_ladder.py`. Each test was `xfail(strict=True)` until its fix landed,
so the fix commit removes the marker. The two Meowth ex tests are still xfail.

| Test | Game | Correct move |
|---|---|---|
| `test_promote_metagross_not_an_unready_skarmory` | `ep130554964_g0` T6 | Metagross ex (M+P), not Skarmory (0 energy) |
| `test_promote_beldum_not_an_unready_skarmory` | `ep130558359_g0` T3 | A Beldum, not Skarmory |
| `test_no_attack_that_leaves_us_with_no_pokemon` | `ep130560830_g0` T5 | End the turn rather than attack with Meowth ex as our only Pokémon |
| `test_meowth_ex_has_a_rules_entry` | `ep130559280_g0` T0 | Meowth ex in `POKEMON` |

## Checks on the Gemini records

- **Meowth ex:** the analyst's missing-entry finding is confirmed; its cost here is 3 of
  25 losses.
- **Skarmory promotions:** neither Gemini record ranked them first. Counting them across
  all games, wins included, is what showed the size: 15 vs 0.
- **Close races:** "lost close races to one-hit KOs" (analyst) holds for about a third of
  losses. Those are matchups for the search work, not single-move bugs.
