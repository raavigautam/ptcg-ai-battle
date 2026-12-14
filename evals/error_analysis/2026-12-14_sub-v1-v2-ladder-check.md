# sub-v1 and sub-v2 on the Kaggle leaderboard, 12:40 UTC check

Data: Railway run `20261214-124057_c82e1406-321f-41` on `main` `4957018`:
`kaggle competitions submissions`, `tools/kaggle_episodes.py` for both submissions,
`tools/analyze_losses.py` on each replay folder and `tools/opponent_pool.py --print`.
0 errors or timeouts in all 121 ladder episodes. The Gemini strategy review of sub-v2's
losses (`GEMINI_MODEL` = `gemini-4-hydrogen`, ~97k-token prompt) hit its 600 s read timeout
with no answer, so there is no Gemini record. The replay viewer skipped 5 sub-v1 games
(`TypeError: '<' not supported between 'str' and 'int'`, episodes 130539906 and 130566518).
This is counted from the episode table and the tag counts. No games were read yet, so the
causes below are leads, not a diagnosis.

## Scores and records

| | Score | Ladder matches (best of 3) | As seat 0 | As seat 1 |
|---|---|---|---|---|
| sub-v1 (v2, ref 59849224) | 449.1 (440.5 at 09:56) | 33–42 (44% ± 11%) | 20–21 | 13–21 |
| sub-v2 (v3, ref 59860137) | 394.6 | 18–28 (39% ± 14%) | 5–10 | 13–18 |

The two records are not significantly different (overlapping margins), but sub-v2 scores
55 points lower. sub-v1 has recovered from 3–6 in its first 9 matches to 30–36 since.

## By opponent archetype

Archetype from the opponent's deck list (`opponent_pool.py` lines); "seen before" means the
deck matched one already in the pool, so the log didn't name it.

| Archetype | sub-v1 | sub-v2 |
|---|---|---|
| Mega Abomasnow ex (Snover, Mega Signal, Waitress) | 12–1 | 7–1 |
| Mega Lucario ex / Fighting (Riolu, Solrock/Lunatone, Premium Power Pro) | 8–7 | 1–5 |
| Teal Mask Ogerpon ex / Grass (Raging Bolt, Hydrapple, Kangaskhan) | 2–8 | 1–1 |
| Alakazam / Dudunsparce | 0–6 | 0–1 |
| Crustle walls | 0–5 | 1–2 |
| Dragapult ex | 0–2 | 1–4 |
| Beldum / Metagross mirrors | 0–2 | — |
| Froslass | 1–1 | 0–1 |
| Other (Archaludon, Okidogi, Munkidori, Ursaluna, Slowpoke, Dhelmise, Cinderace) | 2–4 | 2–1 |
| Deck seen before | 8–6 | 5–12 |

- Abomasnow is the most common deck on the ladder (14 of 76 distinct lists), and both
  versions beat it: 19–2 combined.
- Almost everything else wins against us: Alakazam, Crustle, Dragapult and Metagross
  together 2–19.
- The Lucario/Fighting matchup is the clearest difference: sub-v1 8–7, sub-v2 1–5. The
  sample is small, but it is the next most common deck (16 lists).

## How the losses end (`analyze_losses.py`)

| | sub-v1 (96 lost games) | sub-v2 (65 lost games) |
|---|---|---|
| Opponent took all prizes | 91% | 88% |
| We ran out of Pokémon | 6% | 11% |
| Prizes we took before losing (mean) | 2.08 | 2.17 |
| Losses where we took 0 prizes | 20 (21%) | 18 (28%) |
| We attacked on | 56% of turns | 54% of turns |
| Average bench | 2.61 | 2.24 |

Tags at the end of our turns, in lost games:

| Tag | sub-v1 | sub-v2 |
|---|---|---|
| Attacked with a Basic left in hand and bench room | 48% of games (154 turns) | 52% (104) |
| Ended the turn with a Basic left in hand and bench room | 44% (64) | 31% (34) |
| Attacked without playing a Supporter | 38% (87) | 31% (50) |
| Ended the turn without playing a Supporter | 28% (48) | 28% (34) |
| Attacked without attaching energy | 2% (2) | 14% (12) |
| Ended the turn / attacked without evolving | — | 8% / 6% |

Lessons-learned says to count each pattern in wins too before calling it a cause; the
episode run only tagged losses. "Attacked without attaching energy" and "without evolving"
appear only in sub-v2, so they are leads for v3's new rules (held energy or evolutions).

## Leads, in order

1. **Matchups, not mistakes, decide most games.** We beat one archetype (Abomasnow) and
   lose to most others; a fifth of losses end without us taking a prize. Stage 4 now has
   the decks to measure this on: the pool grew from 29 to 82 decks (53 new real lists).
2. **v3's rules hurt against Lucario/Fighting** (8–7 → 1–5) and **going first** (seat 0:
   20–21 → 5–10). Read those games first.
3. **Benching Basics** is tagged in about half of all losses in both versions. Check the
   same tag in wins before treating it as a cause.

## Next

- Commit the 53 new pool decks (log lines `DECK <file> <ids>`).
- Rerun the Gemini review with `gemini-flash-latest` or fewer games, and fix the viewer's
  `TypeError` on those 5 games.
- Read 50+ lost games in the viewer, tagging by hand (CLAUDE.md error-analysis step), with
  priority on sub-v2 vs Lucario/Fighting and as seat 0.
- Leaderboard decision for the owner: keep both submissions running, or switch the active
  pair. Two more days of episodes would narrow the ±11–14% margins.

## Gemini analyst + manager review (run `20261214-132631_dd9bf2e0-4572-4b`, commit `7359a5a`)

Flash (analyst) read 30 lost games per submission with this doc as input; Hydrogen
(manager) checked both records against our docs and 4 of the most-cited games.
Records: [Flash sub-v2](../../docs/gemini/2026-12-14_133212_strategy-review-sub-v2_gemini-flash-latest.md),
[Flash sub-v1](../../docs/gemini/2026-12-14_133939_strategy-review-sub-v1_gemini-flash-latest.md),
[Hydrogen manager](../../docs/gemini/2026-12-14_134831_manager-review_gemini-4-hydrogen.md).

| Finding (Flash) | Hydrogen | Checked by Claude in the code |
|---|---|---|
| Meowth ex (1071), new in the v3 deck, is missing from `agent/main.py` | plausible | **Confirmed**: in `agent/deck.csv`, absent from `POKEMON`; so `ready()` is False, retreat cost reads 9, `active_value` falls to the default 30 (above Beldum's 10). Game effects not yet read |
| Mega Kangaskhan ex starts Active, is promoted unready, won't retreat at 300 HP (sub-v1) | **confirmed** (ep130538659_g1 T0–T3, ep130537424_g0 T8–T10) | v3 deck dropped Kangaskhan already |
| Unready Mega Skarmory ex starts Active / promoted over Metagross ex | needs evidence (cited game shows otherwise) | Values are as Flash says (`active_value` 70, promote 45); effect unproven |
| Judge discarded/held against Alakazam's huge hands | confirmed at ep130556202_g1 T5, T9; citation T3 wrong | — |
| `combo_live` sends Petrel for Rare Candy with only Metang in play | confirmed stuck state (ep130541434_g1 T5) | — |
| Sylveon Safeguard ignored; Raging Bolt ex not in `DRAGONS`; off-colour energy on Genesect | needs evidence (card ids and effects unchecked) | `DRAGONS = {121}` only; card text needs `deck_check` on Railway |
| Meowth ex never benched from hand | **rejected** (ep130556202_g1 T3 benches it) | — |
| Tag "attacked without attaching energy" holds in sub-v1 | **rejected** (both spot-checked turns attached) | — |

What the manager flagged:
- Flash **misread several turns** it cited (energy attached, opponent hand 4 not 11, Meowth
  benched). Every citation gets opened before it becomes a rule or a test.
- **No win sample**: neither this doc nor Flash counted the tags in wins.
- sub-v2 changed **deck and rules together**, so its Lucario / seat-0 drop can't be put on
  the rules yet; the unconfigured Meowth ex is one candidate.

Manager's next steps (ranked): (1) fix the viewer `TypeError`, commit the 53 pool decks,
check the card ids/weaknesses above with `deck_check`, tag wins too; (2) a 50+ lost-game
analysis with a win comparison, reading the cited games; (3) v2 rules with the v2 vs v3
deck, then each confirmed fix alone through `rule_buildup.sh` (Meowth ex/Kangaskhan
active and retreat, `combo_live`, 0-damage attacks, Budew, Judge); (4) calibrate the search
pilot on the 82-deck pool, then stages 3–4; (5) submit only after 1–4 pass.

Manager's owner decisions: keep sub-v1 active and deactivate sub-v2; use v2 rules + v2 deck
as the A/B baseline until the v3 deck is measured on its own; tag `sub-v1`/`sub-v2`.
