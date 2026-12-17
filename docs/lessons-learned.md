# Lessons learned

Things that surprised us or cost time, so no session has to learn them twice. Every
session reads this file (CLAUDE.md lists it) and **adds an entry in the same commit**
whenever something surprising happens: a wrong assumption, a bug that took a while, a
tool or platform behaving differently than expected, a result that changed a plan.

Format: one entry per lesson, newest first within each section. Say what happened, the
evidence, and what we do now. Keep entries short; link to the analysis or commit for detail.
Don't paste licensed card data here.

## Game and agent

- **2026-12-17 · More data beat a bigger network for the move models, and the plain models made poor test
  pilots.** Doubling the generalist's data (50% to 100%) gave +2.4 points of top-1; a 10× larger network gave
  +0.7 at 14× the play-time cost (3.0 ms a decision). The same models, played without search as step 0's
  pilots, missed the real matchup rates by 0.39 on average with no rank agreement. Also, a hidden-card score I
  wrote (`bce`) averaged over a different candidate set per guess, so it could not compare them. Now: grow the
  data before the network, test pilots with search, and check that a metric's denominator is the same across
  what it compares. ([record](../evals/2026-12-17_v11-step3a-opponent.md))

- **2026-12-17 · One move followed by generic play is not a measure of a strong player's turn.** Scoring
  top players' moves with `generic_choice` for the rest of the turn and the reply put our "best" option
  0.106 win chance above theirs, the same in won and lost games, and the simulated knockout chance was
  barely better than a constant (Brier 0.218 vs 0.243). A gap that doesn't differ between wins and losses
  is the model's error. Now: rollouts that stand for a player use move models (step 3a), and a gap is
  read against won-vs-lost before anyone calls it a mistake. ([record](../evals/2026-12-17_v11-step1-measure.md))

- **2026-12-17 · Folding a long conversation into a strategy doc lost points, and the owner had to
  find them one by one.** The v11 doc missed how win chance is computed, abilities and retreat in the
  turn model, and per-link loop metrics; each surfaced only when the owner asked. Now: when a doc is
  written from a conversation, read the whole thread back and add a table mapping each of the owner's
  points to its section (v11 §10a) before calling the doc done.

- **2026-12-16 · A model that plays like a top player one decision at a time still lost 2–6.** sub-v9's policy
  matches top players' main-step moves 49% on unseen games and 49% on its own training games (no gain from
  more of the same data), with no big "they attack, we'd end the turn" gap; yet on the ladder it threw turns
  away (Boss's Orders then no attack, retreats into unpowered Pokémon) and the search changed 46% of its
  main-step picks. Local smoke tests (vs `first` and v8, a third of the search budget) never showed it. Now:
  judge a new deck or policy against real opponents' games before submitting, and measure whole turns, not
  only single decisions. ([analysis](../evals/error_analysis/2026-12-16_sub-v9-leaderboard.md))

- **2026-12-16 · "Throws away Pokémon ex" was the wrong measure; top players do it too.** I tagged the
  generic fallback's discards as a loss cause: 2.1 Pokémon ex discarded per loss against 0.95 per win.
  Losses are longer and discard more (6.4 cards against 3.9), and on held-out Kaggle decisions Pokémon
  ex were 44% of top players' discards, 53% of the cloned policy's and only 26% of the fallback's.
  Learning the picks still won 14 points, through which cards go, not how many. Now: a per-game count
  is normalised (per discard, per turn) and checked against strong players' decisions before it is
  called a mistake. ([record](../evals/2026-12-16_v9-build.md))

- **2026-12-16 · More search overrides in losses did not mean the search lost the games.** In v9's
  losses to `first` the search overrode the learned policy on 46% of its picks (30% in wins), and one
  game showed it retreating a powered attacker twice, so I called the search the leak and wrote it up.
  The test said otherwise: the policy alone went 49–51 against `first`, the policy with search 66–34.
  Losing positions draw more overrides. Now: a pattern counted in losses is a lead; switch the part off
  and measure before calling it the cause (the 2026-12-14 lesson, again).
  ([record](../evals/2026-12-16_v9-build.md))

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

## Engine and Kaggle

- **2026-12-17 · Kaggle's daily replays keep the search input; I had written that they didn't.** Step 1's
  first record said the gap to top players needed positions "Kaggle replays don't carry", unchecked:
  `games_from_env` dropped `search_begin_input` before anyone looked. The first daily run found it on 100%
  of 93,019 decisions, so the forward model restarts from any top player's position. Now: `games_from_env
  (keep_input=True)` keeps it, and a claim about what a data source lacks is checked by counting first.
  ([record](../evals/2026-12-17_v11-step1-measure.md))

- **2026-12-17 · The daily index lists a day before its dataset can be downloaded.** v9.3's build read
  2026-12-16's manifest (1,807 episodes) at 00:53 UTC, but the whole-day download answered "not found",
  and the 429 back-off retried it for ~33 minutes (60+120+300+600+900 s) before skipping the day. Now:
  `day_zip` skips a day at once when Kaggle says not found; only rate limits and network errors wait.


- **2026-12-16 · Nobody near the top plays our deck, and daily datasets shrank.** v9's Mode A
  (clone top players piloting our deck) found 0 of 3,666 top-half seats within 30 cards of our
  Metagross list; the most any deck shared was 29. The two daily datasets were 0.7 GB each, not the
  ~20 GB the v8 probe saw, so a day now downloads in ~20 s. Now: count a data source for the exact
  slice a plan needs before building on it; for our deck, learning comes from our own search
  (Mode B). ([record](../evals/2026-12-16_v9-build.md))

- **2026-12-15 · Kaggle rate-limits per-file dataset downloads: ~850 in ~28 minutes, then 429.**
  In run `20261215-163122_1152d3c2-5ff6-49` the success rate fell from ~99% to ~36% after ~28
  minutes. 36% was exactly the bucket's share of the shuffled tasks, which pointed at Kaggle before
  any message did. The run kept only its first 10 errors (all from before), so the cause, `429 Too
  Many Requests` on `api.kaggle.com/v1/datasets.Data`, only showed in the final summary, and each
  failure had spent ~65 s retrying. Two minutes later even one `ListDatasets` call got 429 ("You
  have been rate limited"). Cost: 2,392 of 4,286 tasks never ran. Now: pull Kaggle data in bulk
  (`--whole-day`: one request per daily dataset, read from the zip), wait minutes, not seconds,
  on a 429, stop a source after 25 failures in a row, and print error kinds while a run is going,
  not only at the end. Before any pull of 1,000+ files, count the requests it makes.

- **2026-12-15 · Kaggle's daily episode datasets exist, and their index sorts first.** The v8 plan
  named datasets we had never used; a probe found one playground dataset a day (~1,700 episodes,
  ~21.5 GB raw, `manifest.csv` with `avg_score`) whose replays rebuild with our existing code. The
  probe's first run opened `...-episodes-index` (newest, one manifest of the daily datasets) as if
  it were a day. Now: filter `-index` out, and read a dataset's `manifest.csv` before its files.
  ([record](../evals/2026-12-15_v8-step1-probe.md))

- **2026-12-15 · The engine has a seed inside, but its API hides it; a shim reached it
  without a rebuild.** The source has a seeded `mt19937` and a `deviceRand` switch, but the
  only battle start the Python API exposes sets a random seed and `deviceRand = true`, and
  the run image had no compiler. Since `libcg.so` links `libstdc++` dynamically, a 40-line C
  library loaded first replaces `std::random_device`; seeded runs now reproduce exactly on
  the official binary. Now: read the engine source before planning a patched build, and
  prefer a seam around the official binary to a rebuild.
  ([record](../evals/2026-12-15_seeded-engine.md))

- **2026-12-15 · Pairing barely helps when the two agents play different decks.** v6 vs v5
  paired gave ±2.0% against ±2.1% unpaired, with 53% of pairs split: a seed fixes the random
  numbers, not the cards they turn into. With the same deck it is the opposite (v6 vs v6:
  every pair mirrored, margin 0). Also, a paired A/A test always reads 50.0% ± 0.0%, so it
  checks determinism, not the eval. Now: count on pairing for same-deck A/Bs (v7 vs v6) and
  measure the margin it actually gives there.

- **2026-12-15 · A search agent's A/B costs about 70× a rule agent's, even with small
  searches.** `agent/` at 22 ms per move took 1,046 s for 2,000 matches; v6 took 15 s. Now:
  search A/Bs run at a small `SEARCH_BUDGET_SCALE` with `--engine-seed`, and full-budget runs
  stay at a few hundred paired games.

- **2026-12-15 · Kaggle asks for the deck once per match, and agent state lasts all three
  games.** The v7 smoke test logged 30 agent instances in Kaggle's env: each got one deck
  request and saw 2+ rounds. Our docstring said "first call of each game", and v6 resets its
  per-game memory only on the deck request, so v1–v6 carried walls, item-lock and KO
  tracking from game 1 into games 2–3. Also: the env loads the agent's own `libcg.so` as a
  separate copy, so searches don't touch the live game. Now: per-game state resets on a new
  `current.round`; per-match facts (opponent cards seen) are kept on purpose.
  ([record](../evals/2026-12-15_v7-smoke.md))

- **2026-12-14 · Read an API's signature before writing experiments against it.** The first
  search probe guessed that `search_begin` takes the observation's input string; it needs
  the observation dataclass plus our guesses for every hidden zone, so the whole Railway
  run produced no measurements. Now: the call is written down in docs/game-rules.md
  (Lookahead), and a probe prints signatures before trying calls.

- **2026-12-14 · Kaggle's simulator has no strong opponents to offer.** It is the same
  engine we already run, with only `random` and `first`; other teams' agents are never
  shared. Opponent strength has to come from us: a search pilot that plays any deck
  through the engine's forward model ([record](../evals/2026-12-14_search-pilot.md)).

- **2026-12-14 · Kaggle episode replays name teams, not submissions.** The replay's
  `info.Agents` has only `Name`, and the team showed as "Gautam Reddy" in older episodes
  and "Bridgerunners" in newer ones; the first `kaggle_episodes.py` run found no seat.
  Now: it matches any of our team names (`--team`), and self-play counts as seat 0.

- **2026-12-14 · Kaggle's step log is offset and its game log uses names.** In
  `env.steps`, the observation a player answered is in step i and their answer in step
  i+1; after a game ends, the waiting player keeps a stale observation from the last
  game. The per-game final states live in `steps[0][0]["visualize"]`, whose log types are
  names (`"Result"`), not the engine's numbers (23). Now: `kaggle_env_match.py` handles
  all three when it rebuilds replays.

- **2026-12-14 · `kaggle-environments` ships its own engine build.** Its `cabt` env loads
  `libcg.so` from the pip package, not from the competition data, so the stage 3 check
  only needs the built submission. Now: it runs on Railway (see docs/architecture.md §5).

- **Kaggle loads `main.py` with `exec()` in an empty namespace.** No `__file__` or
  `__name__`, the agent is the *last* callable defined, and the agent's folder is on
  `sys.path` only while the file loads. Now: imports go at the top, never inside
  `agent()`; `tests/test_agent.py` checks this; `run_matches.py` loads agents the same way.
- **The engine can't reproduce games on its own.** It seeds from `std::random_device` and
  shuffles with it directly, so `--seed` only fixes the starter bots' and agents' Python
  `random`. Now (2026-12-15): `--engine-seed` seeds it for local evals (entry above).
- **The sample's `libcg.dylib` is Apple Silicon only.** Intel Macs must compile the
  engine (`scripts/build_engine.sh`); Linux uses the official `libcg.so` as is.
- **The local runner matches Kaggle's own environment.** Over 400 matches vs `first`,
  7.8% (local) vs 7.0% (Kaggle `cabt` in Docker). Now: the fast local runner is trusted
  for evals; the Docker check stays as a final gate.

## Infrastructure

- **2026-12-17 · A data pass that returned Python dicts per decision ran out of memory, and its workers
  outlived it.** v11 step 3a's 15-day run sent ~1M training decisions from pool workers to the parent as dicts
  (~8 KB each in the parent; measured 243 MB for 24k locally) and was killed at the container's 8 GB in pass 2,
  before any training; the orphaned workers kept the container alive for 3 hours. Now: workers write compact
  float16 array shards to disk and return paths, training reads arrays, pool workers die with their parent
  (`PR_SET_PDEATHSIG`), and a run's memory is measured on a scaled fake run before it goes to Railway.

- **2026-12-17 · A killed step left a run billed and idle for 3 hours.** v11 step 3a's data pass hit
  the 8 GB memory limit and was killed; its worker processes lived on holding ~6 GB and the output
  pipe, and the entrypoint waited on `tee`, so the container never exited. Now: `RUN_CMD` runs in its own
  process group, the entrypoint waits on it and kills the group afterwards. Also: memory per worker
  is checked before a run that reads tens of thousands of episodes (8 workers × ~1 GB filled the limit).

- **2026-12-17 · A run that uploads only at its end loses everything when stopped.** The v9.3 build
  trained its value model in its first hours, then spent hours more on A/Bs; the owner stopped it to
  free Railway, and the weights (and the extracted data) went with the container. Now: runs checkpoint
  `logs/` and `reports/` every 10 minutes and on SIGTERM, and scripts bank weights and data right after
  making them (`scripts/checkpoint.sh`); `upload_results.py links <run id>` finds what a stopped run banked.

- **2026-12-16 · `GROUPS` is a bash builtin.** `scripts/deck_value_retrain.sh` read
  `GROUPS=${GROUPS:-g1,g4}`; bash's own `GROUPS` array (the user's group ids) was already set, so the
  trainer got `--groups 0` and the run stopped after a 12-minute extraction. Now: script variables get
  specific names (`FEATURE_GROUPS`), and a run can reuse an earlier run's data (`FROM_RUN`). Other names
  bash sets: `HOSTNAME`, `RANDOM`, `SECONDS`, `PPID`, `UID`.

- **2026-12-16 · Two agents in one process shared helper modules by name.** `run_matches.py` loads
  both agents into one Python process; the second agent's `import policy_features` (or `search_core`)
  got the first agent's module from `sys.modules`. It hadn't mattered (v8 and v9 ship identical
  helpers), but v10 vs v9 would have played v9 with v10's features, and its weights would have failed
  to load, so v9 would have played the generic fallback without an error. Found while freezing v9.
  Now: the loader gives each agent its own copies (`tests/test_run_matches_loader.py`).

- **2026-12-15 · One timed-out file failed a 5,000-file fetch.** `fetch_runs.py get` stopped on
  the bucket's first HTTP 408, so the search diagnostics never ran. Now: each file is retried
  4 times, and `get <run> logs replays/<folder>` downloads only what a tool needs.

- **2026-12-14 · A stale `origin/main` made the doc check blame merged work.** A cloud
  session's clone held an old `origin/main`, so the Stop hook counted every commit merged
  since (including `agents/v2`, `agents/v3`) as this session's change and asked for v2/v3
  strategy docs, with no file changed. `git fetch origin main` cleared it. Now:
  `tools/check_docs.py --hook` fetches the base branch first (15 s limit, skipped offline).
  Also: the Railway connector's own per-tool setting on claude.ai prompts even when
  `.claude/settings.json` allows the tool; set the tool to "Always allow" there.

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

- **2026-12-14 · The cloud session can push branches but not tags.** `git push origin
  sub-v1` was cut off by the git proxy and the GitHub API refused to create the ref.
  Now: submissions are logged in `evals/submissions.md`; the owner adds `sub-vN` tags.
- **2026-12-14 · Starting a Railway run cancels the one still uploading.** A run's
  matches end minutes before its replay upload does (6,000 files took ~3 minutes).
  Now: check the previous run's log for `Run finished` before redeploying.

- **2026-12-14 · A summary statistic was wrong and I repeated it.** `analyze_losses.py`
  printed "prizes A took" from the opponent's prize pile; I reported v1's losses as
  close races (5.2–5.7 prizes) when v1 took 1.3. Reading one game showed it. Now: the
  tool is fixed, and a headline number gets checked against a few games before it's
  reported.

- **2026-12-14 · New threads start from `main`, not from the branch we work on.** All
  the docs, the session hook, Railway setup and v1 lived on `railway-runs` and a
  `claude/...` branch; `main` was 26 commits behind, so a new thread would have seen
  none of it. Separately, `docs/deck.md` missed a deck change. Now: merge finished work
  to `main`, and `tools/check_docs.py` (CI + Stop hook) catches changes that skip their doc.

- **2026-12-14 · Railway can't build a commit it hasn't seen yet.** Calling `redeploy`
  with a commit SHA in the same batch as the commit and push gave "No commit found for
  SHA" twice. Now: commit, push, read `git rev-parse HEAD`, then redeploy. Typing a SHA
  from memory failed the same way two more times (2026-12-14) and twice more (2026-12-15, the second
  time on the sub-v7 submit):
  always paste the output of `git rev-parse HEAD`, never a remembered or shortened one.

- **2026-12-14 · Private links let a keyless session read the bucket.** S3 needs keys,
  which can't live in the Claude sandbox, but a presigned link carries its own signature.
  Allowing the bucket hosts in the session's environment was enough to open run pages.
- **2026-12-14 · Railway's watch pattern blocks more than pushes.** With
  `__no_auto_deploy__`, re-connecting the GitHub source was also SKIPPED; I had told the
  owner it would start a run. What works: `redeploy` with `commitSha` (or
  `latestCommit`). Now: the playbook says so, and a claim about how a platform behaves
  gets checked before it's reported.
- **2026-12-14 · A network call with default timeouts can hang a paid run for hours.**
  The first Railway run finished its matches in 1.6 s, then the bucket upload stalled
  with zero CPU and no output; botocore's defaults (60 s timeouts, several retries per
  file) would have kept the container alive for hours.
  Now: check external services *before* the expensive part, set short timeouts and a
  hard `timeout` on every network step, and print enough (never secrets) to diagnose.
- **2026-12-14 · Work left on the laptop is invisible to cloud sessions.** Cloud sessions
  start from GitHub only; anything not pushed doesn't exist for them.
  Now: push (with the owner's OK) before switching devices; docs live in the repo.
- **2026-12-14 · Forked worker processes share one random state.** With
  `ProcessPoolExecutor` on Linux (fork), every worker starts with the parent's `random`
  state, so "random" bots make the same choices in every worker.
  Now: each worker reseeds in its initializer (fresh entropy, or `seed*1_000_003 + m`
  per match with `--seed`).
- **2026-12-14 · `os.cpu_count()` reports the host's cores inside containers.**
  Now: `run_matches.available_cpus()` uses the affinity mask capped by the cgroup quota.
- **2026-12-14 · Railway's `railway.toml` / `railway.json` is deprecated.** New services
  can't use it, and it stops working on 2027-01-01. Now: service settings are set through
  the Railway connector and recorded in `docs/architecture.md`.
- **2026-12-14 · Environment variable names are case-sensitive.** The Kaggle token was
  first saved as `Kaggle_API_token`; the Kaggle CLI only reads `KAGGLE_API_TOKEN`.
  Now: check variable names with `get-service-config` (names only) after the owner sets one.
- **2026-12-14 · Kaggle now issues a single API token.** Kaggle CLI 2.x reads
  `KAGGLE_API_TOKEN`; the legacy `KAGGLE_USERNAME` + `KAGGLE_KEY` pair still works.
- **2026-12-14 · The Claude cloud session can't reach Kaggle or the results bucket.**
  Its network allows neither host, and S3 needs keys inside the sandbox. Anything that
  needs competition data (card names in `narrate.py`, `analyze_losses.py`) runs on
  Railway, and results are read from the run's logs.
- **2026-12-14 · Downloading the data on every run is unnecessary.** Now: it lives on the
  `kaggle-data` volume, with a download timestamp and `REFRESH_DATA=1` to pick up Kaggle
  updates.
