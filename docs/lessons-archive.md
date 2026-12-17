# Lessons learned: archive

Entries moved out of [lessons-learned.md](lessons-learned.md) on 2026-12-17 (owner: cut what every
session loads): agent-rule lessons from v1-v8 and Gemini-review lessons. Still true; read them when
working on those parts.

## Game and agent

- **2026-12-15 · A mirror A/B can't judge a change meant for other decks.** The v8 ship gate
  (2,000 paired v8-vs-v7 matches, ~4 hours) tested a value model trained on 11 deck types only in
  our own mirror, where it rarely meets the positions it knows best. The owner stopped it at 100
  matches and submitted. Now: before booking a long A/B, ask whether the games it plays can show
  the change at all; for deck-general changes, play the real pool decks or let the leaderboard
  judge. ([record](../evals/2026-12-15_v8-step4.md))

- **2026-12-15 · The learned value model beats v7's heuristic everywhere, and features, not model
  size, are its limit.** On 4,612 held-out states (175 unseen games) a 61-feature MLP scored AUC
  0.800 against 0.734 for v7's six-term `evaluate()`, ahead in every phase. A tree model, as a
  ceiling, scored only 0.807, and turns 1-6 stay hard for every model (0.61-0.67). Now: improve the
  inputs (hand, typed energy, deck archetype), not the network; judge early-game features on the
  turns 1-6 column. ([record](../evals/2026-12-15_v8-step2-baseline.md))

- **2026-12-15 · Save a compact board, not just features, when extracting training data.** The
  first extraction stored only the 61 base features, so every new feature idea (typed energy,
  hand, archetypes) needed the replays downloaded again, and Kaggle limits downloads. Now: each
  sample keeps a compact board (and both decks, training only), so new features are computed from
  saved boards in minutes.

- **2026-12-15 · Dropping losses-only folders removed most of the bucket.** 79 folders saved with
  `--replays losses` held 7,244 of 9,296 bucket samples (78%), leaving 2,052; keeping them would have
  pulled the labels toward losses. Now: eval runs that may feed training save `--replays all`.

- **2026-12-15 · A time budget designed on a guessed decision count left most of the time
  unused.** v7 step 3 split 120 s over an assumed 30 searches per game; the A/B counted ~56,
  and a 24-world cap ended each search in ~0.5 s of its 2 s, so full-budget games used 5–36 s.
  Now: measure decisions per game (search records) before setting a budget, and size caps so
  the budget, not a cap, ends a search. ([record](../evals/2026-12-15_v7-step3.md))

- **2026-12-15 · A "switch it off" sanity check is only exact if every change is off.** v7 with
  `AGENT_OFF=search` went 994–1006 vs v6, not 1000–1000: `round_reset`, now firing, still
  differed in 28 of 1,000 pairs. Now: the no-op check switches off every new rule
  (`AGENT_OFF=search,round_reset`), and each rule is measured on its own.

- **2026-12-15 · An A/B in the mirror can't measure a fix for something the mirror never
  does.** `round_reset` vs v6 gave exactly 1000–1000 with every pair split: v6's stale
  per-game fields (item-lock turn, walls, a pending hit) only fire against decks that lock
  items or wall us, which the v6 mirror never does. The same run hinted the runner's `round`
  never reached the agent (`setdefault` can't overwrite a key the engine already sends), so
  the reset now also fires on the turn going back. Now: before an A/B, name the games where
  the change can fire and play those; and a fix that relies on an input checks the input
  arrives. ([record](../evals/2026-12-15_v7-step2.md))

- **2026-12-15 · The smallest fix in the analysis was the biggest one in the A/B.** Latias ex's
  locked turn looked minor (8 turns in sub-v5's losses, 6 in wins), but reading the lock from
  the engine's options (a ready Active with no attack offered) was worth +4.5 points vs sub-v5,
  more than the three rules aimed at the top loss causes together (≈0 in the mirror). Counting
  turns in losses only showed how often it hit leaderboard games, not how often it hits all
  games. Now: rank fixes by an A/B, not only by loss counts; and prefer reading a game state
  from the engine's options over tracking it ourselves. ([record](../evals/2026-12-15_v6-run.md))

- **2026-12-15 · A fix that fires is not a fix that wins.** v5's `paid_retreat` did what its
  test asks: 3 paid retreats into Deoxys, which hit Crustle from 150 to 30. Crustle stayed at
  20% (2–8; sub-v4 4–16), because nothing finished a 30-HP Crustle. Deoxys was knocked out,
  a powered Metang was evolved into an ex, and Beldum sat unpowered. Now: a fix is checked
  through to the end of the game it came from, not only the decision it targets.
  ([analysis](../evals/error_analysis/2026-12-15_sub-v5-leaderboard.md))

- **2026-12-15 · The agent knows walls by card id, and the ladder has more walls.**
  `damage()` returns 0 only for Crustle. sub-v5 attacked a Sylveon for 0 on 19 turns in a
  row and lost at 6–6 on prizes by running out of cards, holding Boss's Orders; Cornerstone
  Mask Ogerpon ex took 7 more attacks for 0. Now: proposed rule (v6) to treat any Pokémon our
  attack did 0 to as a wall, from what the board shows, whatever its id.

- **2026-12-15 · A leaderboard finding reversed on new games.** sub-v4's "a bench of 2-prize
  ex loses to Dragapult ex" (4 losses) didn't hold in sub-v5's 20 Dragapult games: 9 of 10
  wins had 2+ support ex benched, against 3 of 10 losses. Holding that fix (v5 Fix 5) for data
  was right. Now: a finding from fewer than ~10 games is re-counted on the next submission's
  games before it becomes a rule.

- **2026-12-14 · A "prefer the right energy type" bonus lost 11 points; "never the wrong
  type" gained 6.** v5's X-Boot fix had both. Measured apart, the penalty for energy a
  Pokémon can't use helped (+5.8 vs v2), and the +200 for filling a typed slot pulled energy
  off the main attacker onto any benched Pokémon with an open slot (−11). A first guess (the
  order energies arrive in) explained only part of it. Now: a rule with two parts is A/B'd
  part by part before it is called a fix. ([record](../evals/2026-12-14_v5-run.md))

- **2026-12-14 · Two cards added for a matchup never did their job, because the rules didn't
  know their energy.** sub-v4 added Deoxys (needs three Psychic) and Mega Excadrill ex (needs
  three Metal). X-Boot places energy without looking at its type, so Deoxys got Metal and
  Excadrill got Psychic. Neither attacked in any lost leaderboard game. Separately,
  `score_retreat` never pays a retreat cost when the Active is "ready", even when it does 0
  damage: Metagross ex hit Crustle for 0 on 8 turns with a powered Deoxys on the bench. Both
  submissions are 0–8 against Crustle. Now: a new attacker gets a test that it can be
  powered with the energies the deck brings, and that we switch into it in its matchup.
  ([analysis](../evals/error_analysis/2026-12-14_sub-v3-sub-v4-leaderboard.md))

- **2026-12-14 · The v2 A/B measures a near-mirror, not the leaderboard.** v3 tied v2 locally
  (47.7%) but scored below it on Kaggle; v2 plays our own Metal deck, while the ladder brings
  Crustle, Budew, Dragapult ex and swarms. The leaderboard gap was also within noise at the
  time (sub-v1 33–42, sub-v2 18–28: 44% ± 11% vs 39% ± 14%; sub-v2 later rose to 417.9). Now:
  read leaderboard results with their margins, and the next eval work is a pilot strong enough
  to make the real-deck ladder trustworthy.

- **2026-12-14 · Four A/B runs chased the wrong cause; reading the games found it.** v4.1 lost
  15 points to its Drilbur line. Switching off routing, ranks and card entries changed
  nothing, and a bench-timing guess was nearly shipped. Counting choices in 499 lost games
  showed Mega Excadrill ex used its 90-damage attack in 462 of 462 attacks: every attack
  scored the same, so the first listed won. Now: a card with two attacks gets a test that
  the stronger one is chosen, and an unexplained A/B result is followed by reading games
  before writing a fix. ([analysis](../evals/error_analysis/2026-12-14_v4.1-drilbur-line.md))

- **2026-12-14 · A rule that fixed one Mega ex moved the bug to another.** v3 stopped
  promoting an unready Kangaskhan and lowered unready Metagross ex to 8, but left Skarmory ex
  at 45. With Kangaskhan out of the deck, sub-v2 promoted an unready Skarmory and lost it for
  3 prizes in 15 losses and 0 wins. Fixing the promotion lost to v2; the real gap was that we
  never used Latias ex's free retreat to pull it out on our turn (0 of 21 times). Now: a rule
  about one card is written for the whole class (every 3-prize Pokémon: `mega_pivot`), and a
  fix is checked against the step that actually costs the game, not only the first one.
  ([analysis](../evals/error_analysis/2026-12-14_ladder-losses-hand-read.md))

- **2026-12-14 · A deck change shipped a card the rules don't know.** The v3 deck added
  Meowth ex (1071), but `agent/main.py` has no entry for it: it can't tell when Meowth ex
  can attack, reads its retreat cost as 9, and may start it Active. Found by the Flash
  analyst, confirmed in the code. Now: every Pokémon in `agent/deck.csv` needs an entry in
  `POKEMON` (worth a test).

- **2026-12-14 · Gemini's citations are often wrong.** The Hydrogen manager opened 4 games
  Flash cited and found several misread turns (energy said missing was attached; a
  4-card hand called 11). Now: open each cited turn before writing a rule or a test from it.

- **2026-12-14 · A first-option pilot makes the ladder too easy.** v2 beat 22 of 30 pool
  decks 96–100% when they were played by `agents/pilot`, but went 8–17 against the same
  decks on Kaggle. Kaggle's simulator can't help: it only offers `random` and `first`, and
  other teams' agents aren't shared. Now: build a stronger generic pilot and check the
  ladder against real results before trusting it. ([record](../evals/2026-12-14_v3-run.md))

- **2026-12-14 · 98% against `first` didn't predict the leaderboard.** sub-v1 (v2) beat
  `first` 98% and v1 84%, then went 3–6 on the ladder against decks we had never played
  (Crustle, Budew, Dragapult ex, single-prize swarms). Its rules were then patched from
  about 12 lost games, too few to count causes, and v3 regressed. Now: a pool of
  leaderboard decks (some held out) joins the evals, and error analyses count causes over
  50+ lost games before rules are written. ([audit](../evals/2026-12-14_v3-run.md))

- **2026-12-14 · Nine fixes from leaderboard losses made v3 lose to v2, and no single one
  was to blame.** v3 (Crustle, Budew, Dragapult, Kangaskhan, retreat and bench rules) went
  46.6% ± 2.2% vs v2; switching all nine rules off tied (51.3%), but switching any one
  off left it at 43–48%. Each rule fixed one leaderboard game and cost a little in
  ordinary play. Now: every rule gets a test-only switch (`AGENT_OFF`) and goes in alone
  through `scripts/rule_buildup.sh`; only rules that don't lose to v2 on their own stay.
  The v2 A/B can't reward matchup rules (v2 plays our deck), so those are judged by their
  saved positions and the leaderboard.
  ([record](../evals/2026-12-14_v3-run.md))

- **2026-12-14 · v1 loses on its first turn, not in the late game.** By the end of our
  second turn Metagross ex was in play in 67% of wins but 24% of losses, and at the start
  of that turn wins held Beldum + Rare Candy + Metagross ex 53% of the time vs 13% in
  losses. The first-turn searches chased Basics and Trolley instead of the next turn's
  combo. Now: v2 plans the first turn around the second-turn Metagross ex.
  ([analysis](../evals/error_analysis/2026-12-14_v1-vs-first.md))

- **2026-12-14 · Compare losses with wins before calling something a cause.** Idle tanks
  in the Active spot and Ultra Ball discards were as common in wins as in losses; the
  early Metagross ex was what differed. Now: every error analysis counts each pattern in
  a sample of wins too.

- **2026-12-14 · Answering "go second" plus `first` choosing "go first" means v1 never
  goes first.** All 1,106 games of the v1 run were played second, so the first-vs-second
  question can only be answered with a test that forces each side.

- **2026-12-14 · Changing rules and deck together hides what helped.** v1 brought both
  the play rules and the Metal deck and jumped from about 10% to 96% vs `first`, but
  which change did how much is unknown. Now: change one thing per A/B where possible,
  or run the missing combinations (v1 rules with the old deck) to separate them.

- **2026-12-14 · Check a strategy's card claims against the card data.** The owner's
  pasted plan said X-Boot can power Mega Kangaskhan ex and that Latias ex's Skyliner is
  a retreat you activate. The card list says X-Boot only attaches to Psychic/Metal
  Pokémon and Skyliner is passive (Basics have no retreat cost). Now: v1's rules follow
  the card list, and docs/deck.md records each correction.

- **2026-12-14 · The competition card list has the newest sets.** A guess (from outside
  research) said newer sets like DRI, MEG and POR were likely missing; all 60 cards of the
  owner's deck were there, one ID per name. Now: check the card list
  (`tools/deck_check.py` on Railway) instead of guessing what the pool contains.

- **2026-12-14 · The first Mega ex attacking wins the game.** 178 of v0's 186 losses
  to `first` ended with the opponent's Mega ex big attack knocking out our last Pokémon;
  the opponent had a Mega ex out before us in 87% of losses, and in only 24% of wins.
  Now: v1's rules aim at getting the Mega ex attacking first (bench Basics, search,
  energy on the Basic that evolves, evolve, always attack).
  ([analysis](../evals/error_analysis/2026-12-14_v0-vs-first-railway.md))

- **2026-12-14 · `first` doesn't play our deck.** It has the same Pokémon but more
  search, a switching Stadium and 33 energy (ours 35). I first assumed a mirror match.
  Now: compare both deck lists (the replay viewer shows them) before reading a matchup.

- **2026-12-11 · Always taking the first option beats random play about 93% of the time.**
  The engine lists main-phase options as evolve / attach / play first, then ability,
  attack, retreat, end, so "option 0" is a decent greedy turn order. Evidence: v0 (random)
  went 7–93 vs `first` over 100 matches.
  Now: hand-written turn-order rules come before any search.
  ([analysis](../evals/error_analysis/2026-12-11_v0-random-vs-first.md))

- **2026-12-11 · We lose by running out of Pokémon, not on prizes.** 94% of v0's lost
  games ended with no Pokémon in play; average bench at the start of our turns was 0.55.
  Now: benching Basics is the first rule, and deck Pokémon count is on the list for
  deck building.

- **2026-12-11 · Automatic tags need checking by reading games.** "Energy on the bench
  while the Active can't attack" only showed up when reading narrated games.
  Now: every error analysis reads games with `tools/narrate.py`, not just counts tags.

## Infrastructure

- **2026-12-14 · The free Gemini tier allows 250k input tokens per minute per model.** Two
  ~200k-token Flash reviews started seconds apart: the first got 503 (model overloaded),
  the second 429 (quota). Now: `ask_gemini` retries 429/500/503 after 65 s, then 130 s;
  keep one review under ~200k tokens (about 30 narrated games).

- **2026-12-14 · Hydrogen timed out on a full strategy review.** `gemini-4-hydrogen` gave no
  answer within 600 s for a ~97k-token prompt (12 narrated games + card text), so the run
  ended with exit 1 and no record. Now (owner's design): Flash, which is fast, does the
  full-context analysis; Hydrogen manages, on a small prompt of Flash's records, our docs
  and a few cited games (`tools/manager_review.py`, 900 s limit).

- **2026-12-14 · Railway logs can return lines out of order.** Lines with the same
  timestamp came back shuffled, so a Gemini answer copied from the log was scrambled.
  Now: each run prints a private link to every Gemini record, and the session downloads
  the file from the link (`upload_results.py gemini-links <run id>` for older runs).

- **2026-12-14 · Gemini's answers lived only in run logs and the bucket.** The two
  strategy reviews that shaped v3 weren't in git, so a new session couldn't read them.
  Now (owner's rule): every Gemini answer is printed as a `GEMINI RECORD` block and
  committed to `docs/gemini/` in the same session, card-text quotes removed.

- **2026-12-14 · Pinned Gemini model names get retired for new keys.** The first strategy
  review asked for `gemini-2.5-pro` and got 404 "no longer available to new users".
  Then `gemini-pro-latest` got 429: the free tier allows 0 Pro requests. Now:
  `GEMINI_MODEL=gemini-flash-latest` (an alias, free tier) on Railway; a 404 prints the
  models the key can use. Pro needs billing on the AI Studio project.
