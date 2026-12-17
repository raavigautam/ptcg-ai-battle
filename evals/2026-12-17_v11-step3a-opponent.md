# v11 step 3a: reading the opponent, offline (2026-12-17)

Strategy: [v11](../docs/strategy/v11.md) sections 4.3, 5, 6. Branch `claude/v11-step3-opponent`.
Goal: build the deck belief, hidden-card guesses weighted by behaviour, and one move model per top
deck, and score each on daily-data games none of them was built from. Success check: the section 6
numbers for each, against a simple baseline (the agent's current deck guess, a uniform hand guess,
a generic model and the engine's first option). Using them as test pilots or in the agent waits for
step 0's calibration result.

## What was built

- `agent/deck_belief.py`: `DeckBelief` (posterior over a catalogue of lists from the cards shown,
  game by game: Binomial(k, q_c(n)) per card, a penalty per copy beyond the list), `Rates` (learned
  q_c(n) and p_c), `hand_probs` (uniform or behaviour-weighted chance each unseen card is in the hand,
  mixed over the top 20 lists). Pure Python, about 8 ms per posterior over 300 lists.
- `tools/opponent_model.py` (Railway): newest served day = test day, the rest train. Pass 1 scans every
  episode (decks, teams); the catalogue (exact lists with 2+ seats, top 300) and the field archetypes
  come from training days only. Pass 2 learns q_c(n) and p_c on 1,200 training episodes and collects
  move-model decisions (150 seat-matches per archetype). Pass 3 scores the belief and hand guesses from
  both seats of 600 test-day episodes and collects test decisions (60 seat-matches per archetype).
  Then one model per field archetype plus a generic one, trained in parallel, each with a pick-count model.
- Tests: `tests/test_deck_belief.py` (9), `tests/test_opponent_model_main.py` (the whole run on fake daily
  zips), `tests/test_opponent_model.py` (6: timelines never read the
  hidden hand, cards played from hand, rates, scoring a synthetic match, train and score a move model
  with the seen / new teams split).

- `agents/move_pilot` (step 0's pilot, coordinator's request): plays its deck's move model from
  `move_models/index.json` (generic for held-out or unknown decks), count model at multi-card picks, generic
  fallback, never an illegal move; optional search on top (`MOVE_PILOT_SEARCH=1`). Tests:
  `tests/test_move_pilot.py` (loads like Kaggle, picks the attacker's model, generic for unknown decks, legal
  without models, multi-card counts, helpers identical to `agent/`'s).

## Decisions

- **Right list, three ways:** the exact list (only possible when it is in the catalogue, so the
  catalogue's coverage of the test day is reported), the same archetype, and within 6 cards (`NEAR`).
  Cards right out of 60 is what the hidden-card guesses depend on.
- **Turn 2 / turn 4** are the game's turn counter (both players), read at the viewer's last decision
  at or before that turn in game 1.
- **Hidden cards are scored at the start of each opponent turn** on what they then play from their hand
  (the hand at their first decision, ∩ cards newly shown by the viewer's next look), plus the log-loss
  on the whole hand. Both read the true hand only as a label.
- **Held-out decks** (coordinator, 2026-12-17): ranks 7 and 8 of the top 8 field decks by training-day
  seats, so step 0's test plays them and its overfitting check fires; printed as `HELD_OUT <ids>`.
- **These models are step 0's pilots** (owner's step 0 redesign, PR #35): each ships with a pick-count model
  and `move_models/index.json`; whole-turn agreement is reported for step 0's move check.

## Run

Pending: sent to the coordinator.
`python tools/build_card_table.py && python tools/opponent_model.py --days 4`
(3 training days + 1 test day; estimate 45-60 minutes on 8 CPUs: scan ~7,000 episodes, ~3,500
episodes parsed for rates, decisions and scoring, 11 small models). Outputs:
`reports/artifacts/opponent_model.md` / `.json`, `deck_belief.json`, `move_models/*.npz`.

## Second run: generalist and fine-tuning (queued)

After the forum post (v11 5.1), the coordinator asked for 14+ training days weighted toward recent days,
one generalist model fine-tuned per deck against the separate small models, top-1 on every decision, a
larger network if accuracy still climbs with data, and ms per decision. Built in `tools/opponent_model.py`
(`--gen-seats`, `--gen-hidden`, `--curve`, `--finetune`, `--half-life`, `--probe-days`; `train_deck_policy.train`
takes an `init` model; its standardized inputs are float32 to halve memory). Tested end to end on fake daily
zips (`tests/test_opponent_model_main.py`). Command:
`python tools/build_card_table.py && python tools/opponent_model.py --days 15 --probe-days --half-life 7 --train-seats 300 --test-seats 80 --gen-seats 2000 --gen-test-seats 600 --gen-hidden "256,128,64;128,64;512,256,128" --curve 0.25,0.5 --finetune`.
Risk: memory (about 400k generalist decisions); `--gen-seats` is the knob. Started by the coordinator on
`0793820` (deployment `b9943cc8`), replacing the `cdc7c11` run a minute in, with step 0's field check after it.
`--episode-half pilot|agent` (next commit) splits the training episodes between pilots and in-agent models.

### Run `20261217-071647_3c030d26-32ad-40` (0793820, 4-size sweep): out of memory before training

- `DAYS used` 2026-12-16 (test) back to 2026-12-02, none failed. `PROBE`: 79 of 79 daily manifests download,
  and the oldest day's zip (2026-09-29, 0.37 GB) too: every day back to the start is available.
- Scanned 27,556 episodes (51,498 train seats, 3,614 test seats) in 1,412 s.
- Catalogue (newest 3 training days): 39 lists cover 10,957 of 10,968 seats; 99.86% of test-day seats play
  an exact list in it. Field: 756 27.7%, 678 24.0%, 121 22.3%, 272 9.3%, 96 5.8%, 1406 3.5%, 140 3.2%,
  849 2.5%; `HELD_OUT 140,849`.
- Pass 2 was killed at 3,000 of 4,590 episodes (container limit 8 GB). Workers returned every training
  decision to the parent as a dict (~8 KB each in the parent, measured locally: 243 MB for 24k decisions),
  about a million of them; the workers then outlived the killed parent and held the container for hours.

**Fix (next commit):** workers write each episode's decisions to a small float16 array shard on disk
(`logs/opponent_data/shards/<tag>/<episode>.npz`) and return only its path; training loads arrays (no dict
per decision) and standardizes them in float16 chunks (`fit_arrays`, the same network and Adam as
`train_deck_policy.train`); pool workers ask the kernel to kill them if the parent dies (`PR_SET_PDEATHSIG`);
`--pass-workers` lowers the replay readers if needed. Measured on a scaled fake run (8 workers): parent
46-50 MB whatever the data size (old: 243 MB at 24k decisions), process tree 404-466 MB (old 1,337 MB).
Estimated trainer peak for 2,000 generalist seat-matches (~500k decisions at ~12 options, 100 state + 82
option features): ~2.3 GB plus ~1 GB while loading.

Run `2c144a62` (`18cec87`) still read 5.6-7.8 GB on Railway's memory gauge, from the scan onwards, with the
parent no longer holding decisions. The scan keeps only zip paths and member names, never zip contents; the
gauge counts the page cache of reading ~8 GB of zips, which the kernel reclaims, so it may not be real memory.
Progress lines now print the cgroup's anon memory and file cache apart, the parent's RSS, and which filesystem
holds the zips (a tmpfs `/tmp` would keep them in RAM).

## Results: run `20261217-155431_2c144a62-cac6-44` (`18cec87`, `--episode-half pilot`)

Test day 2026-12-16, training days 2026-12-15 back to 2026-12-02, pilot half of the training episodes
(25,632 training seats), 2,000 generalist seat-matches, 300 per field deck. `HELD_OUT 140,849`; field as in the
killed run. Memory: the run finished without being killed (gauge 5.6-7.8 GB; see above).

Report: `reports/artifacts/opponent_model.md` of the run (16,219 s); numbers below are copied from it.

### Deck belief (1,200 seat-matches of the test day, both seats of 600 episodes)

| checkpoint | belief: exact list / archetype / within 6 cards / cards right | most cards in common (the agent's current guess) | prior | log-loss list / archetype |
|---|---|---|---|---|
| before any card | 0.141 / 0.249 / 0.228 / 24.7 | same | same | 3.02 / 1.85 |
| turn 2 | 0.613 / 0.884 / 0.766 / 53.2 | 0.635 / 0.908 / 0.784 / 54.5 | 0.141 / 0.249 | 1.31 / 0.41 |
| turn 4 | 0.783 / 0.995 / 0.948 / 59.1 | 0.781 / 0.996 / 0.943 / 59.0 | | 0.61 / 0.01 |
| end of game 1 | 0.884 / 1.000 / 0.992 / 59.8 | 0.885 / 1.000 / 0.994 / 59.8 | | 0.26 / 0.00 |
| end of match | **0.938** / 1.000 / 0.998 / 59.9 | 0.921 / 1.000 / 0.999 / 59.9 | | 0.14 / 0.00 |

- The deck is read fast: the archetype by turn 4 in 99.5% of games, the exact list 78% by turn 4 and 88% by
  the end of game 1 (the field is concentrated: 39 lists cover 99.9% of seats).
- The belief is no better than the simple most-cards-in-common guess until the end of the match (93.8% vs
  92.1% exact). It is calibrated, though (log-loss falls to 0.14), so it can weight hidden-card samples,
  which the top-1 guess can't. Slowest archetypes at turn 2: 1406 (41% exact), 121 (48%).

### Hidden cards (16,645 opponent turns)

| turns | guess | p given to cards they then played | mean p over their hand |
|---|---|---|---|
| all | belief, uniform from the list | 0.381 | 0.345 |
| all | belief, behaviour-weighted | 0.381 | 0.345 |
| all | true list (oracle), uniform | 0.397 | 0.359 |
| their turn 3+ | belief, uniform / behaviour | 0.413 / 0.413 | 0.377 / 0.376 |

- **Behaviour weighting adds nothing** (0.381 vs 0.381): the mean-field "they didn't play it, so they
  probably don't hold it" update is too weak as built. Not worth using until it is redone (e.g. learned per
  card and turn, or sampled hands scored by the move model).
- The deck read costs little: the belief's lists give 0.381 against 0.397 with the true list.
- The `bce` column of the report is not comparable between guesses (it averages over a different set of
  candidate cards per guess); ignore it.

### Move models

**Generalist size sweep and learning curve** (2,000 seat-matches, 324,223 training decisions; test: every
decision with 2+ options of 600 test-day seat-matches; ms on one CPU):

| model | hidden | params | data | val top-1 | test top-1, every decision | main step | whole turns | ms features + forward | train s |
|---|---|---|---|---|---|---|---|---|---|
| gen-1 | 128-64 | 32k | 100% | 0.546 | 0.545 | 0.468 | 0.183 | 0.21 + 0.03 | 1,426 |
| gen-0 | 256-128-64 | 88k | 25% | 0.512 | 0.503 | 0.427 | 0.164 | 0.21 + 0.06 | 329 |
| gen-0 | 256-128-64 | 88k | 50% | 0.537 | 0.522 | 0.445 | 0.171 | 0.21 + 0.05 | 794 |
| gen-0 | 256-128-64 | 88k | 100% | 0.551 | 0.546 | 0.467 | 0.186 | 0.21 + 0.05 | 1,797 |
| gen-2 | 512-256-128 | 258k | 100% | 0.551 | 0.547 | 0.467 | 0.182 | 0.21 + 0.22 | 1,994 |
| gen-3 | 1024-512-256 | 844k | 100% | **0.561** | **0.552** | 0.477 | 0.189 | 0.21 + **3.02** | 5,655 |

- **Data helps more than size:** 25% → 50% → 100% of the data gave +1.9 and +2.4 points and is still
  climbing; 32k → 258k parameters gave +0.2, 844k +0.7 more at 14× the forward time (3.0 ms a decision, which
  matters inside search rollouts). More seat-matches is the cheaper next gain.
- Against the forum post's 70.8% on all decisions we are 15-20 points short.

**Per field deck** (test top-1 on every decision; whole turns in brackets):

| deck | share | separate model | generalist (gen-3) | fine-tuned from gen-3 | first option |
|---|---|---|---|---|---|
| 756 | 27.7% | 0.529 (0.159) | 0.559 (0.169) | **0.572** (0.174) | 0.276 |
| 678 | 24.0% | 0.565 (0.171) | 0.589 (0.180) | **0.605** (0.177) | 0.283 |
| 121 | 22.3% | 0.526 (0.189) | 0.546 (0.198) | **0.567** (0.208) | 0.279 |
| 272 | 9.3% | 0.508 (0.210) | 0.477 (0.193) | **0.539** (0.228) | 0.251 |
| 96 | 5.8% | 0.565 (0.219) | 0.544 (0.199) | **0.590** (0.229) | 0.356 |
| 1406 | 3.5% | 0.600 (0.193) | 0.606 (0.187) | **0.623** (0.196) | 0.322 |
| 140 (held out) | 3.2% | — | 0.484 (0.213) | — | 0.348 |
| 849 (held out) | 2.5% | — | 0.410 (0.079) | — | 0.281 |

- Fine-tuning beats both the separate models and the generalist on every deck (+1.5 to +3.1 points over the
  generalist). Teams not seen in training score 0.5-6 points lower (e.g. 272: 0.497 seen vs 0.449 new).
- Whole turns match only 16-23% of the time: one wrong decision in a turn breaks it.
- A deck the generalist never saw is played poorly: 849 (Mega Lopunny ex, our v11 deck) 0.410 and 8% whole
  turns. Its own fine-tuned model comes from the agent-side run.
- Pick counts (count model vs the player's count): 0.83-0.96 per deck.

### Step 0's field check with these pilots (partial: 12 of 28 pairs, 10 matches each)

Mean absolute error 0.386 against the real matchup rates, 25% of pairs inside the margin, rank correlation
−0.01, 0 errors: **the plain move-model pilots do not reproduce real matchups.** The worst pairs involve the
held-out deck 140, played by the generic model: it lost 0-10 to 1406, 678 and 272 and 1-9 to 756, where the
real rates are 0.37-0.76. A cloned policy without search plays far below the players it copies (v9's lesson
again); the next pilot test is `MOVE_PILOT_SEARCH=1` and fine-tuned models for every deck, including the held-out
ones once they are no longer held out.

## Next

The agent-side run (`--episode-half agent --held-out 140`, 1024-512-256, `--finetune`) started on main `e6efe50`
(deployment `587a9bd1`): it gives `ft-849`, the v11 agent's own policy for Mega Lopunny ex (v11 §14).
