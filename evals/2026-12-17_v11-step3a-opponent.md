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

**Generalist size sweep** (validation top-1 on held-back training episodes, every decision with 2+ options):

| model | hidden | params | val top-1 | train time |
|---|---|---|---|---|
| gen-1 | 128-64 | 32k | 0.5462 | 1,426 s |
| gen-0 | 256-128-64 | 88k | 0.5506 | 1,797 s |
| gen-2 | 512-256-128 | 258k | 0.5506 | — |
| gen-3 | 1024-512-256 | 844k | **0.5607** | 5,655 s |

Size gives little: 32k to 258k parameters moved validation top-1 by 0.4 points, and 844k added 1.0 more at
three times the training time. The owner chose the 844k size for the next runs.

**Fine-tuned from gen-3 vs separate per-deck models** (test day, per field deck, coordinator's summary):

| deck (main attacker) | 756 | 678 | 121 | 272 | 96 | 1406 |
|---|---|---|---|---|---|---|
| fine-tuned (ft-*) test top-1 | 0.574 | 0.604 | 0.568 | 0.530 | 0.595 | 0.605 |

Separate small models (arch-*) scored 0.50-0.58 on the same decisions: fine-tuning from the generalist wins on
every deck. Against the forum post's 70.8% on all decisions, we are ~10-17 points short, with an MLP over our
hand-made features on CPU (theirs: a 1.4M-parameter Transformer, 9.38M decisions).

**Step 0 field check:** stopped at 15 of 28 pairs (owner: no trust in this eval yet; submit and check); partial
results banked with the run.

**Pending (report link requested):** deck belief at turn 2 / turn 4 / end of game 1, hidden-card scores, the
learning curve, whole-turn agreement, seen vs new teams, ms per decision, and the arch-* numbers per deck.

## Next

The agent-side run (`--episode-half agent --held-out 140`, 1024-512-256, `--finetune`) started on main `e6efe50`
(deployment `587a9bd1`): it gives `ft-849`, the v11 agent's own policy for Mega Lopunny ex (v11 §14).
