# Architecture change log

Every change to how code is built, run, evaluated or stored, newest first. Moved out of
[architecture.md](architecture.md) on 2026-12-17 (owner: cut what every session loads); new lines go here.

- 2026-12-20 — One-shot Battery utility training and episode holdout on eval-runs.
- 2026-12-19 — Battery challenger stages an isolated proposal module, resolves attack effects from prior games and compares by paired engine seed.
- 2026-12-19 — Trainer Desk runs two fixed Battery audits asynchronously, with private progress and decision links.
- 2026-12-19 — Verify explicitly transferred policy weights against the exact Battery list and donor, leaving the normal V11 bundle check unchanged for other decks.
- 2026-12-19 — Isolated V11.4 battery candidates, paired transfer diagnostic and game-level setup report.
- 2026-12-19 — Trainer Desk computes public ladder diagnostics from bucket manifests and replay indexes, links to reviewed positions and reports observed Prize trades.
- 2026-12-19 — Trainer Desk requires six characters and limits failed logins to five per minute per worker.
- 2026-12-19 — Private Trainer Desk service reads replay and run artifacts, saves per-step owner reviews and exports feedback. Ladder and Kaggle environment reports use separate schemas.
- 2026-12-19 — Added per-run metrics and compact summaries before upload, with direct replay navigation for filtered flags.
- 2026-12-18: Trainer Lab as a private Claude artifact with a dataset picker (`model_replay_view.py --lab`), so the
  owner keeps one link; first dataset sub-v11. `model_replay.py` captures the v11.2 agent's search log (v11_core).
- 2026-12-18: sub-v11.2 submitted (ref 60076607) with `FROM_RUN=20261218-171659_01d2aacc-588a-47 ./scripts/build_v11_2.sh`
  (run `20261218-185711_8fdfa9d5-68d8-48`); its models committed to `agent/`.
- 2026-12-18: `kaggle_env_match.py` unpacks under a file lock (parallel stage 3 checks raced); `build_v11_2.sh FROM_RUN=<run>`
  takes steps 1-5's models from a run's banked artifacts.
- 2026-12-18: `scripts/build_v11_2.sh` (rewritten): daily top games -> chain tables -> `train_v11_value.py` -> chain blend refit ->
  `opponent_model.py` with `POLICY_FEATURES=v11_features` -> vendor -> stage 3 -> submit. `build_submission.sh` drops the
  pre-v11 modules when the folder has `v11_features.py`; `v11_bundle.py` checks v11 loaders. The v8-recipe draft run
  (`d628e3c3`) was cancelled before training.
- 2026-12-18: sub-v11.1 submitted from `agent/` (`build_card_table`, `v11_bundle.py check`, `submit.sh`) with no stage 3
  gate, on the owner's call; `agents/v11` freezes sub-v11; `model_replay.py` reports worlds finished per search.
- 2026-12-18: `tools/kaggle_episodes.py --keep-input`; `tools/model_replay.py` re-runs `agent/` on a submission's
  leaderboard positions and `tools/model_replay_view.py` builds its interactive page (§6.5). First read of sub-v11
  (run `20261218-080532_65427dd7-84fd-43`).
- 2026-12-18: sub-v11 submitted with `RUN=20261217-210132_587a9bd1-6d87-48 ./scripts/submit_v11.sh` (run
  `20261218-024705_d659ee92-5928-44`, ~43 minutes). The listing after the submit (`kaggle … submissions | head -6`) no
  longer fails the run under `pipefail` (`|| true`); `tools/search_smoke_report.py` skips turn_search records.

- 2026-12-17: v11 submission script `scripts/submit_v11.sh` (`RUN=<step 3a run>`; Railway: Kaggle token, bucket
  keys, card data): fetches that run's `reports/artifacts`, vendors `move_models/` + `deck_belief.json` into `agent/`
  with `ft-849.npz` as our policy (`tools/v11_bundle.py vendor`, in the container only), checks the bundle, builds,
  plays stage 3 (`N_FIRST` 6 vs `first` and `N_RANDOM` 3 vs `random`, two processes side by side,
  `--fail-on-error`), gates on `tools/v11_bundle.py kenv` (searches scored leaves, 0 leaf and search errors, move
  models and belief loaded, slowest game ≤ `MAX_GAME_S` 300 s of our time) and submits only then (`SUBMIT=0` stops
  before). With full search a game may take up to ~240 s, so the gate is roughly 30-60 minutes.
- 2026-12-17: v11 build ([record](../evals/2026-12-17_v11-build.md)): `scripts/build_submission.sh` runs
  `tools/v11_bundle.py check` on any folder with `move_policy.py` (the move models in `move_models/`, the deck
  belief and our deck's policy must ship and load; `ALLOW_NO_MOVE_MODELS=1` for test builds) and prints ms per
  decision. `tools/v11_bundle.py vendor <artifacts>` copies a step 3a run's `move_models/` and `deck_belief.json`
  into `agent/` (committed: ids and numbers only). Search time per game rises to a 240 s target, 420 s hard stop.
- 2026-12-17: v11 step 4 ([strategy](strategy/v11.md) 4.4, [record](../evals/2026-12-17_v11-step4-search.md)):
  `scripts/turn_search_smoke.sh` (Railway: card data) plays `tools/turn_search_dev` (v9's policy and deck with
  `agent/turn_search.py` on top, eval only) against `OPP` (`agents/v9`), seeded, `N` (10) matches at `SCALE`
  (0.3), every decision of ours logged to `logs/turn_search.jsonl`; `tools/turn_search_report.py` prints
  decisions and searches per game, ms per world and per leaf, branching share, changed moves and errors
  (`reports/artifacts/turn_search_report.txt`). `MOVE_MODELS_RUN=<run>` fetches step 3a's move models for the
  opponent's replies. Cost not yet measured: at full budget a game may search up to ~300 s, so 10 matches
  (~25 games) at scale 0.3 is roughly 20-40 minutes on 8 CPUs.
- 2026-12-17: v11 step 3b ([strategy](strategy/v11.md) 4.1, 4.2, 4.6): `scripts/chain_tables.sh` (Railway: Kaggle
  token, card data) rebuilds 600 top daily episodes of 2026-12-13..15 and the 200 of 2026-12-16 into replays under
  `/tmp/chain-replays` (outside `replays/`: not uploaded, no viewer pages), learns `agent/chain.py`'s tables with
  `tools/build_chain_tables.py` and scores the chain on 2026-12-16 (step 1's bar). Output
  `reports/artifacts/chain_tables.json` (numbers and card ids only; committed as `agent/chain_tables.json`, shipped
  with the agent) and `chain_eval.json`. Roughly 20-40 minutes on 8 CPUs (not yet measured).

- 2026-12-17: v11 step 3a ([strategy](strategy/v11.md) 4.3, 5): `tools/opponent_model.py` (Railway: Kaggle
  token, card table) downloads the newest `--days` daily datasets (the newest served one is the test day), builds
  the deck-belief catalogue and learned rates and trains a move model per field archetype on the other days, and
  scores them on the test day; report and weights in `reports/artifacts/` (`opponent_model.*`, `deck_belief.json`,
  `move_models/`), decisions in `logs/opponent_data/`, checkpointed after each pass. Runs only through the
  coordinator session. ~45-60 minutes on 8 CPUs with `--days 4`.
  `agents/move_pilot` plays those models as step 0's pilots (`scripts/field_check.sh PILOT=agents/move_pilot`,
  weights committed under `agents/move_pilot/move_models/` after the run; `MOVE_PILOT_SEARCH=1` adds search).
  Second recipe: `--days 15 --gen-seats 2000 --finetune ...` downloads 15 daily datasets (~0.7 GB each), scans
  ~27,000 episodes, trains generalists one at a time on all CPUs and fine-tunes per deck: roughly 1.5-2.5 hours on
  8 CPUs (not yet measured); `--probe-days` checks how far back the daily datasets download.
  The first such run (`3c030d26`) was killed at the 8 GB limit in pass 2; decisions now go to float16 shards in
  `logs/opponent_data/shards/` (uploaded with the run's logs) and the parent stays ~50 MB; `--pass-workers` caps
  the replay readers. All 79 listed daily datasets (back to 2026-09-29) still download.

- 2026-12-17: `railway/entrypoint.sh` runs `RUN_CMD` in its own process group (`setsid`), waits for it
  rather than for `tee`, and kills the group when it ends or the container is stopped. Run
  `20261217-071647_3c030d26-32ad-40` (v11 step 3a) was killed for memory at ~7.9 GB (the limit is 8 GB);
  its worker processes kept the output pipe open and the container idled, billed, for 3 hours.

- 2026-12-17: v11 step 1 ([record](../evals/2026-12-17_v11-step1-measure.md); owner: leaderboard data only,
  measure only the new model). `tools/daily_turns.py` (Railway, Kaggle token) rebuilds the newest daily
  datasets' top episodes as replays (`replays/daily-top`, both seats measured; `games_from_env(keep_input=True)`
  keeps `search_begin_input` if Kaggle's log has it). `tools/turn_metrics.py` (no engine) labels every turn of
  any replay folder: damage, knockouts, prizes over 2 turns, a judge value model's turn gain and calibration,
  non-prize endings and their risk flags, end-of-turn tags, an agent's own chain prediction. `tools/turn_regret.py`
  (engine) gives the gap to top players on daily games, or turn regret on an agent's games, plus simulated
  chain predictions. `run_matches.py --search-inputs` keeps positions in replays; an agent's `LAST_PREDICTION`
  is logged as `pred`; agents without `LAST_SEARCH` still get their search record (play unchanged).
  `scripts/turn_measure_daily.sh` (`DAYS`, `EPISODES`, `TOP_FRAC`, `JUDGE`, `REGRET_GAMES`): ~20-40 minutes on
  8 CPUs; `scripts/turn_measure.sh` does the same for the v11 agent's games once it exists.
  `daily_turns.py --date` pins the day measured; `turn_measure_daily.sh` defaults to `DATE=2026-12-16` (held out
  from step 3a's models), 200 episodes.
  `turn_regret.py --move-models <dir>` (and `MOVE_MODELS` in the script) plays both sides of every rollout with step
  3a's move models (`tools/move_policy.py`, each side its own deck's model); output `turn_metrics_daily-top-move.json`,
  the generic baseline `turn_metrics_daily-top.json`. `MOVE_MODELS_RUN=<run id>` fetches them from that run's bucket folder
  (`fetch_runs.py get <run> reports/artifacts/move_models`, into `runs/<run>/...`) and fails if `index.json` is missing.

- 2026-12-17: v11 step 0 redesigned (owner: only real leaderboard data, no old submissions):
  `scripts/calibrate.sh` and `tools/calibration_report.py` removed before any match finished (runs
  `972b2811`, `445f55f8`, the second stopped by step 1's run `31975f2c`). Step 0 now checks pilots
  against the real deck-vs-deck matchup matrix of the daily leaderboard games ([strategy](strategy/v11.md) §12).
  `meta_report.py --write-decks` writes the matrix (`matchups` in `meta.json`, `MATCHUP` lines);
  `scripts/field_check.sh` (Railway: Kaggle token, card data) plays every pair of the 8 field decks pilot vs
  pilot and `tools/field_check.py` compares with the real rates. 28 pairs × 10 matches with two search
  pilots at scale 0.3: roughly 45-90 minutes on 8 CPUs (not yet measured).

- 2026-12-17: **Runs checkpoint their outputs** (owner: a stopped run must keep its weights and
  outputs). While `RUN_CMD` runs, the entrypoint uploads new or changed files in `logs/` and `reports/`
  to `runs/<run id>/` every `CHECKPOINT_MIN` (10) minutes, and once more when the container gets
  SIGTERM (a new deployment replacing it). Run scripts call `scripts/checkpoint.sh` right after a step
  worth keeping: `deck_value_retrain.sh` after extraction and after training, `calibrate.sh` after each
  agent (with a partial report). Replays still go only at the end (thousands of files). A checkpoint
  prints `Artifact <name> (private link...)` for new artifacts; for any earlier or stopped run,
  `python railway/upload_results.py links <run id> [folder]` lists private links to what it banked.
  Found when the v9.3 run was stopped and its trained weights, held only in the container, were lost.

- 2026-12-17: v11 step 0 ([strategy](strategy/v11.md) §12): `tools/meta_report.py --write-decks decks/meta`
  writes the top archetypes' most common lists (`--decks-k`, `--min-share`) and `meta.json` (field share,
  weights). `scripts/calibrate.sh` (Railway: Kaggle token, card data) builds the field, pulls our
  leaderboard scores (`kaggle competitions submissions --csv`), plays every submission's frozen folder
  against each field deck (search pilot, seeded, `N`=12 per deck, scale 0.3) and ends with
  `tools/calibration_report.py`: field score per agent, Spearman vs the leaderboard, group check
  (sub-v7/v8 vs sub-v9/v9.1); report in `reports/artifacts/calibration.*`. Not yet run; 11 agents × 8
  decks × 12 matches is ~1,000 search games, roughly 1-2 hours on 8 CPUs.

- 2026-12-16: v9.3 ([strategy](strategy/v9.3.md)): `scripts/deck_value_retrain.sh` takes `BASE`
  (agent whose value weights are replaced; default `agents/v9`), `OPPS` (agents the candidate plays,
  `N` paired matches each), `REF` (a reference pair on the same seeds) and `REPORT_ANCHORS`, and
  copies the card table into every agent with a value model. `extract_value_features.py --anchors`
  takes groups separated by `|` (a seat is kept if its deck holds any group) and prints samples per
  group; `train_value_model.py --report-anchors` adds held-out metrics per deck. v9.3's run
  (8 days, all episodes, 8,000 bucket games, three 400-match A/Bs at scale 0.3) takes ~4 hours on 8 CPUs.

- 2026-12-16: sub-v9.2 (v9.1 without search, `4c5d054`, `SRC=agents/v9_2`) submitted from Railway (run
  `20261216-192253_c9fdbc69-f0c3-49`), ref 59979772, gated by stage 3 (20 matches vs `first`, 10 vs `random`;
  no leaf check: nothing to score without search). Without search a stage 3 match takes about a second.

- 2026-12-16: sub-v9.1 (v9 + deck-specific value model, `be48da1`, packed with `SRC=agents/v9_1`) submitted
  from Railway (run `20261216-184248_5d5ced83-701c-49`), ref 59979005, gated by stage 3 and `tools/leaf_check.py`
  in the same `RUN_CMD` (`export SRC=... SEARCH_SMOKE_LOG=logs/kenv.jsonl && build && check first && check random
  && leaf_check && submit`).

- 2026-12-16: `scripts/build_submission.sh` takes `SRC=agents/<folder>` to pack a frozen folder instead of
  `agent/` (v9.1 ships from `agents/v9_1` while v10's work sits in `agent/`); the card table built into
  `agent/` is copied in. `tools/leaf_check.py logs/kenv.jsonl` is sub-v8's Kaggle-env leaf check as a
  tool (exit 1 on 0 model leaves or any leaf error), run after stage 3 with `SEARCH_SMOKE_LOG=logs/kenv.jsonl`.

- 2026-12-16: `scripts/deck_value_retrain.sh` (Railway: Kaggle token, bucket keys, card data) retrains the
  search's leaf value model on our deck's positions only: `extract_value_features.py --anchors 96,756` keeps
  only seats whose deck holds every anchor card, `train_value_model.py --baseline agents/v9/value_weights.npz`
  scores the shipped model on the same held-out states, then a paired seeded A/B (v9 + new weights vs
  `agents/v9`, `SEARCH_BUDGET_SCALE=0.3`) and 100 matches vs `first`. Weights come back as an artifact link.
  Cost: extraction up to 90 minutes (7 daily datasets), training minutes, A/B ~20-30 minutes on 8 CPUs.

- 2026-12-16: `tools/compare_top_players.py --agent agents/v9 --days 1 --ours replays/<run>` (Railway: Kaggle token,
  card data): the model's pick vs top players' moves on held-out daily-dataset games with our deck (by
  context, and at the main step as "they did X, we would do Y"), and on our own games the search's overrides;
  report with card names to `reports/artifacts/compare_top_players.md` (private link, never committed).

- 2026-12-16: sub-v9 (v9: learned policy prior + v8 search, Ogerpon / Kangaskhan deck, `44beee6`, PR #25)
  submitted from Railway with the stage 3 gate in the same `RUN_CMD` (run `20261216-150817_bd62b14f-01e0-41`),
  ref 59971994. The command lacked sub-v8's Kaggle-env leaf check; v10's submit adds it back.

- 2026-12-16: v10 ([strategy](strategy/v10.md), [record](../evals/2026-12-16_v10-build.md)): `tools/run_matches.py`
  gives each agent its own copies of its helper modules (`sys.modules` had handed the second agent the
  first one's `policy_features`, `search_core`...; no effect so far, v8 and v9 ship identical helpers).
  `train_deck_policy.py` also trains a pick-count model (`--count-hidden`, `c_*` arrays in the same
  weights file) on Mode A's multi-card answers and reports count accuracy. `agents/v9` freezes sub-v9.

- 2026-12-16: `train_deck_policy.py` Mode A also learns multi-card picks (discards, bench, search
  targets) and reports them apart as exact sets, with a second offline gate; a multi-card record keeps
  `picks` and the fallback's `base_picks`. Run cost unchanged apart from epochs (~2 min each).

- 2026-12-16: v9 deck switch (owner): `agent/` plays the Ogerpon / Kangaskhan toolbox with no card rules
  (policy + search + `search_core.generic_choice`); v6's rules run only in `agents/v8`, and the v1-v7
  saved-position tests load it. `scripts/rule_buildup.sh` now defaults to
  `AGENT=agents/v8` (its v3-v6 switches). `train_deck_policy.py` Mode A keeps float32 features per decision (`.pkl.gz` in
  `logs/policy_data/`) and takes `--keep-frac`; a run of `agents/v8` still needs the card table copied in.

- 2026-12-16: `tools/meta_report.py` (Railway: Kaggle token, card data): win rate per deck archetype
  (main attacker) over the newest `--days` daily playground datasets, overall and in each day's top
  half, with each archetype's most common list (`DECK` lines) and top teams; report in
  `reports/artifacts/meta_report.*` (private links; holds card names, never committed as is).
  `train_deck_policy.py` Mode A now matches decks on anchor cards (`--anchors`, default our evolved
  2+-prize attacker line), not on the whole list (owner: "the complete deck will never match").

- 2026-12-16: v9 steps 1–3 ([strategy](strategy/v9.md), [record](../evals/2026-12-16_v9-build.md)):
  `tools/run_matches.py` adds the agent's `LAST_SEARCH` (candidates, mean leaf scores, v6's move) to
  each searched decision line as `search`. New `tools/train_deck_policy.py` (Railway: Kaggle token
  for Mode A, card table): `--kaggle-days` reads whole daily zips (as `extract_value_features.py
  --whole-day`) and keeps seats playing our deck; `--selfplay-per-deck N` plays `agent/` against every
  tuning pool deck (search pilot, `SEARCH_BUDGET_SCALE=--scale`, `--replays all`); decisions go to
  `logs/policy_data/*.jsonl.gz`, weights and report to `reports/artifacts/policy_*` (private links).
  `scripts/build_submission.sh` fails without `agent/policy_weights.npz` (`ALLOW_NO_POLICY=1` for test
  builds) and builds the card table when it is there. `agents/v8` freezes sub-v8; a run of it needs
  the card table copied in (`cp agent/card_table.json agents/v8/`), or it silently plays v7's heuristic.
  Cost: Mode A ~20 GB download and ~1-2 minutes of parsing per day on 8 CPUs; Mode B at scale 0.3
  roughly 20-25 s per game, so 21 decks × 20 matches (~1,000 games) ≈ 45 minutes on 8 CPUs per round.
  Self-play runs several decks side by side (each `run_matches` call gets min(matches, CPUs)
  workers), after the first smoke run kept 6 of 8 CPUs idle with 2 matches per deck.

- 2026-12-16: `tools/ladder_health.py` checks a submission's leaderboard episodes for errors we might
  miss (statuses, Kaggle error fields, time left, odd results, agent log lines), §6.5.

- 2026-12-15: sub-v8 (v8: learned value model at v7's search leaves, `main` `e3782f4`, PR #23)
  submitted from Railway with the stage 3 gate in the same `RUN_CMD` (run
  `20261215-232345_c89ae009-e67e-42`), ref 59939638, on the owner's call without the ship gate. The
  submit command now also checks the model scored leaves inside Kaggle's environment (search log
  `SEARCH_SMOKE_LOG=logs/kenv.jsonl`, exit 1 on 0 leaves or any leaf error), since a missing numpy
  or card table would silently fall back to v7's heuristic.

- 2026-12-15: v8 step 3: `agent/value_weights.npz` (base+g1+g4) is committed, so every run of
  `agent/` must build `agent/card_table.json` first (`python tools/build_card_table.py && ...`),
  or the agent silently falls back to v7's heuristic. Search records gain `leaf` (model leaves, ms,
  errors) and, in log runs, `means_h`/`chosen_h` (v7's heuristic on the same leaves);
  `search_smoke_report.py` summarizes them ([record](../evals/2026-12-15_v8-step3.md)).
  `tools/value_scale_report.py <search log>` compares the two scorers' score gaps (needs only the
  log; on Railway, `fetch_runs.py get <run> logs` first).

- 2026-12-15: `extract_value_features.py --whole-day` downloads each daily episode dataset in one
  request (kept zipped in the temp dir, replays read from it, at most two days on disk) instead of
  one request per episode, waiting 1-15 minutes on a 429. The first extraction hit Kaggle's rate
  limit after ~850 per-file downloads; the run container has ~2 TB free. Baseline recorded in
  [evals](../evals/2026-12-15_v8-step2-baseline.md).

- 2026-12-15: `extract_value_features.py` prints error kinds with each progress line and stops
  Kaggle downloads after `--kaggle-breaker` (25) failures in a row, retrying one in 100; the first
  extraction lost most Kaggle downloads after ~850 (likely throttling, see lessons learned).

- 2026-12-15: v8 step 2, feature groups (owner's plan: one re-extraction, one ablation pass):
  `extract_value_features.py` also writes `<name>_boards.jsonl.gz`, one compact board per row
  (`value_features.compact`: only what the features read; the opponent's hand as a count), so new
  features never need a re-download. `build_card_table.py` adds type, weakness, resistance, typed
  attack costs and effect flags (numbers only; `agent/card_table.json` stays git-ignored and is
  built on Railway). `train_value_model.py --ablation` computes groups g1 (typed energy, KO
  reach), g2 (hand by kind, tools, abilities, stadium) and g3 (Pokémon-id counts) from the boards
  and keeps each only if held-out MLP AUC rises by `--min-gain` (0.002); the weights file records
  its groups and vocabulary. Owner's addition: g4, deck archetypes. Each board also carries both
  players' 60-card decks from the replay (training only); the trainer clusters the training split's
  real decks into as many archetypes as are played (each by >= 0.3% of decks, cap 48; the log
  prints the count and coverage) and g4 counts each side's *shown* cards (in play, tools,
  discard) that match each archetype's core cards, so the hidden deck is never a feature. The
  ablation's last step tries g3, g4 and g3+g4 and keeps the best if it clears the bar; the weights
  file stores the archetype signatures (`arch`).
- 2026-12-15: v8 step 3 wiring: `search_core.evaluate` scores non-terminal leaves with the learned
  value when `agent/value_weights.npz` and `agent/card_table.json` are both present (else v7's six
  terms, now `heuristic()`); `AGENT_OFF=value_model` switches it off for A/Bs.
  `scripts/build_submission.sh` builds the card table into the archive whenever weights are
  shipped, and fails without it, so it must run where `data/` is (Railway).

- 2026-12-15: v8 step 2 tooling: the run image installs scikit-learn (`requirements.txt`; training
  only, the submission stays numpy). `tools/train_value_model.py` trains the value model on an
  extracted `.npz` (fetched with `fetch_runs.py get <run> logs`) and writes
  `reports/artifacts/value_weights.npz` + a report. `upload_results.py` now prints a private
  link for every file in `reports/artifacts/` (`Artifact <name> (private link, valid 7 days)`),
  so the session downloads weights exactly and commits them (logs reorder lines).

- 2026-12-15: v8 step 1: `tools/extract_value_features.py` (Railway: Kaggle token, bucket keys,
  `agent/card_table.json`) streams Kaggle's daily playground episodes (top `avg_score`) and
  bucket replays one file at a time (never stored, 8 processes), and writes the value model's
  training set to `logs/value_data/<name>.npz` + `.json`, uploaded with the run. Bucket folders
  saved as losses-only are detected and dropped. About 30–60 minutes for 3,000 episodes.

- 2026-12-15: v8 step 1: `tools/build_card_table.py` (Railway, needs `data/`) writes the derived
  numbers-only card table `agent/card_table.json` (git-ignored; owner's audit decision, §4 data
  rules unchanged: no names or text). `--report` prints how the CSV columns parsed.

- 2026-12-15: v8 step 1 ([strategy](strategy/v8.md)): `tools/value_data_probe.py` (Railway: Kaggle
  token, card data, bucket keys) checks the training data for the value model: Kaggle's daily
  episode datasets (manifest, one replay, downloaded to a temp folder and deleted), our own
  episode counts, replays already in the bucket (keys only), card CSV columns. Read-only.
  `agents/v7` freezes sub-v7.

- 2026-12-15: sub-v7 (v7: v6 rules + 2-ply search, commit `46ec9f2`, PR #21) submitted from Railway
  with the stage 3 gate in the same `RUN_CMD` (run `20261215-153640_ac0e1a0e-851f-4e`), ref 59926371,
  on the owner's go-ahead without the full-budget A/B gate. With search on, the stage 3 gate takes
  ~9 minutes for 4+4 matches (one process, ~12–14 s per game).

- 2026-12-15: v7 step 4 ([record](../evals/2026-12-15_v7-step4.md)): a full-budget v7 game now
  plans ~70–76 s of search, so a full-budget A/B of 400 matches takes ~2–3 hours on 8 CPUs
  (§7); search records also log `round_reset` resets, walls and the candidate options.
  `tools/search_diagnostics.py replays/<run> <search log>` (Railway: needs card data) prints
  per-turn decision counts, the 2-ply check and sample overrides. PR #20 (step 3) merged.
  `fetch_runs.py get <run> [subfolders...]` retries each file and can fetch only some folders.

- 2026-12-15: v7 step 3 ([record](../evals/2026-12-15_v7-step3.md)): the agent searches at
  high-leverage picks and ships `agent/deck_prior.json` (21 real pool decks, held-out ones
  excluded), built by `tools/build_deck_prior.py` (`--check` in CI). `search_smoke_report.py`
  also summarizes per-search records. A full-budget game can now use up to ~120 s of search
  (400 s hard stop): run search evals with a small `SEARCH_BUDGET_SCALE` (§7).

- 2026-12-15: v7 step 2 ([record](../evals/2026-12-15_v7-step2.md)): `scripts/ladder.sh` with
  `PILOT=search` also copies `agent/search_core.py` into each pilot folder (the pilot's rollouts
  use its generic policy; `SEARCH_ROLLOUT_POLICY=first` for the old ones). `run_matches.py` adds
  `current.round` (1, 2, 3) to observations, as Kaggle does. `search_smoke_report.py` counts
  step 2's checks. PR #18 (seeded engine) merged. After run `20261215-075846_8444104c-ad94-4f`:
  `run_matches.py` always sets `current.round` (it used `setdefault`, which an engine-sent value
  would block) and logs the engine's own value as `engine_round` in each replay's start line.

- 2026-12-15: Seeded local engine for paired evals (v7 step 1): `tools/engine_seed/rd_shim.c`
  (a `std::random_device` replacement, built by `scripts/build_engine.sh`; the run image now
  installs `gcc libc6-dev`), `tools/seeded_engine.py` (gate, self-check, paired stats),
  `run_matches.py --engine-seed`. Test-only `SEARCH_BUDGET_SCALE` in `agent/search_core.py`
  scales search budgets for fast A/Bs. Engine facts behind it (source read on Railway):
  `ApiBattleStart` takes no seed and sets `deviceRand = true`; searches use the agent-side
  engine state (`AgentStart`), not the battle's. Validated in run
  `20261215-062553_5f9bc79c-3939-4d` ([record](../evals/2026-12-15_seeded-engine.md)): v6 vs v5
  seeded twice gave the same 1258–742, and `agent/` (v6 + searches) the same again.

- 2026-12-15: v7 step 0 ([strategy](strategy/v7.md), [record](../evals/2026-12-15_v7-smoke.md)):
  `agent/search_core.py` probes the forward model after v6's move and, when `SEARCH_SMOKE_LOG`
  is set (Railway/local only), writes one JSON line per probe; `tools/search_smoke_report.py`
  summarizes errors, ms per search, libcg copies loaded and match memory.
  `tools/kaggle_env_match.py` now prints and records our charged time per game (mean, max)
  and the slowest move (`game_s_mean`, `game_s_max`, `move_ms_max`), for v7's 300 s gate.
  `agents/v6` freezes sub-v6.

- 2026-12-15: sub-v6 (v6, `main` `02fd536`, PR #16) submitted from Railway with the stage 3 gate in
  the same `RUN_CMD` (run `20261215-043946_dda57311-b2b3-4f`), ref 59901904, §8.

- 2026-12-15: `scripts/rule_buildup.sh` lists v6's switches (`seen_wall`, `keep_nonex`,
  `recycler_type`, `attack_lock`); `agents/v5` freezes sub-v5 as an A/B baseline (`OPP=agents/v5`).

- 2026-12-14: sub-v5 (v5, `main` `2992ddf`) submitted from Railway with the stage 3 gate in the
  same `RUN_CMD` (run `20261214-214143_b4d28df3-470e-45`), ref 59888393, §8.

- 2026-12-14: `scripts/rule_buildup.sh` takes `SET` (switch only these rules, keep every other
  rule on: a new version's fixes on top of the last one) and lists v5's switches
  (`xboot_type`, `paid_retreat`, `low_deck`, `crustle_keep`). New `tools/probe_select.py`
  prints the raw selection of a decision context from replays (used to find X-Boot's
  `contextCard`). `agents/v4` freezes sub-v4 as an A/B baseline.

- 2026-12-14: `.claude/settings.json` allows, without a prompt (owner's request): the Railway
  tools for runs (`set-variables`, `redeploy`, `get-logs`, `list-deployments`,
  `get-service-config`, `get-bill`) and `git push -u origin claude/*`. Deleting or changing
  Railway infrastructure still asks. A submission is a `redeploy`, so "submit only with the
  owner's go-ahead" is now kept by the session, not by a prompt. sub-v4 submitted (ref 59885345).

- 2026-12-14: Eval-system check (owner's request, run `20261214-191902_297dc428-4fd0-42`): v4.1
  vs itself 50.0%, vs a copy in another folder 50.8%, `first` vs `first` 50.3%, Kaggle's env
  96.0% vs `first` (local 97.1%); 0 errors. `scripts/rule_buildup.sh` lists v4.1's switches
  (`engine_first`, `priority_fix`, `active_first`, `drilling`).

- 2026-12-14: `scripts/rule_buildup.sh` lists v4's switches (`excadrill`, `psychic_ko`); the four
  rules v4 dropped are gone from it. `agents/sub_v3` freezes sub-v3 as an A/B baseline.

- 2026-12-14: sub-v3 (v3 + `mega_pivot`, commit `469f4cc`) submitted from Railway with the
  stage 3 gate (run `20261214-164751_e2a9e7ac-2cc4-42`), §8.

- 2026-12-14: Gemini analyst + manager (§6.6): `strategy_review.py` takes `--docs`, `--label`,
  `--timeout`; new `tools/manager_review.py` (Hydrogen) validates the Flash analysts' records
  and our docs, spot-checks cited games, and ranks next steps.

- 2026-12-14: sub-v2 submitted from Railway with stage 3 as a gate in the same command
  (`build && check first && check random && submit`), §8. Status rows brought up to date.

- 2026-12-14: `tools/kaggle_env_match.py --fail-on-error` exits 1 when our agent errs, so
  stage 3 can gate a submit in the same `RUN_CMD` (`check && check && submit`).

- 2026-12-14: `scripts/ladder.sh` takes `PILOT=search` (pool decks played by
  `agents/search_pilot` through the forward model) and `SET=real`, and ends with
  `tools/ladder_calibration.py` (ladder vs v2's real Kaggle result per deck, `kaggle_v2` in
  `pool.json`). `run_matches.py` also records player B's time and fallbacks.

- 2026-12-14: `tools/search_probe.py` probes the engine's forward model on Railway for a
  deck-agnostic search pilot (§6.8, §8). Gemini records are copied from private links,
  not from the log (§6.6).

- 2026-12-14: Pool committed (23 real + 6 Gemini decks, 2 held out). `upload_results.py`
  prints a private link to each Gemini record after upload, and `gemini-links <run id>`
  lists them for an older run (logs reorder lines, so records are copied from the links).

- 2026-12-14: Every Gemini answer is recorded (`tools/gemini_record.py`: log block, card-text
  quotes removed) and committed to `docs/gemini/` by the session; `RUN_ID` is exported
  to `RUN_CMD` by the entrypoint.

- 2026-12-14: Opponent pool and first ladder (§5, §6.8): real leaderboard decks from
  replays, Gemini-projected decks checked by code and the engine, a first-option pilot,
  `scripts/ladder.sh`. Gemini now also builds decks (§2).

- 2026-12-14: `scripts/rule_buildup.sh` fixed: it stopped before the last rule under
  `set -e`; it also takes `AGENT` (another folder, e.g. the v3 deck).
- 2026-12-14: `scripts/rule_buildup.sh`: plays v3 with all switchable rules off, each
  rule on by itself, then all on, against `agents/v2` (§6.2).

- 2026-12-14: `tools/strategy_review.py`: a Gemini strategy reviewer runs at the end of a
  Railway run, reads lost games and proposes rule changes (§6.6). New secret
  `GEMINI_API_KEY` on `eval-runs` (§4).

- 2026-12-14: `tools/kaggle_episodes.py` downloads a submission's leaderboard episodes
  (Kaggle CLI `competitions episodes/replay/logs`) on Railway and rebuilds them as
  replays for the viewer; see §6.5. First used on sub-v1 (ref 59849224) after its score
  fell from 600 to 485.

- 2026-12-14: First Kaggle submission, from Railway (run `20261214-060448_728c5bdc-e554-43`,
  ref 59849224, `main` commit `571991b`, agent v2). Logged in `evals/submissions.md`. The
  cloud session can't push git tags (proxy and API refuse), so `sub-vN` tags are the
  owner's to add.

- 2026-12-14: `tools/check_docs.py` added: CI fails a PR whose change skips its doc
  (deck -> docs/deck.md, runs/infra -> this file, agent -> evals/), and a Claude Code
  Stop hook asks the session to fix it before finishing. New sessions start from `main`,
  which had none of these docs; PR #1 and the v1 branch were merged so they do.

- 2026-12-14: Stage 3 passed on Railway for v1 (run `20261214-045537_c053b0b3-63b0-4e`):
  195–5 vs `first` (97.5% ± 2.2%; local runner 95.8% ± 1.8%), 200–0 vs `random`, 0 errors.
  `kaggle_env_match.py` now records replays rebuilt from Kaggle's step log.

- 2026-12-14: Stage 3 moved to Railway: the run image installs Kaggle's `cabt` environment
  (`kaggle-environments` 1.33.3, no extra dependencies) and `rsync` for
  `build_submission.sh`. `redeploy` with `commitSha` builds commits from any branch of the
  repo (v1 runs used `claude/admiring-hawking-q1hfck`). `tools/probe.py` prints the
  observation format from real games; `agents/v0` keeps v0 as a baseline opponent.

- 2026-12-14: Replay viewer ran on real games (run `20261214-035019`, 222 pages). Long mistake
  tags overflowed a phone screen and hid the step controls; fixed by wrapping them.
- 2026-12-14: Replay viewer: every game gets a phone page (decks, result, step-through), linked
  from a private index printed by each run. Replays now record both decks. The cloud
  session's environment allows the bucket hosts so Claude can open the pages.
- 2026-12-14: Second Railway run passed end to end on `51172c7`: stored data reused,
  bucket check OK, 200 matches vs `first` 21–179 (10.5% ± 4.2%; first run 6.5%, pooled
  8.5%, in line with the laptop's 7–8%), 0 errors, 0 fallbacks, 1.6 s on 8 CPUs, 370
  files uploaded in 9 s. Runs start with `redeploy` + `commitSha`.
- 2026-12-14: First Railway run: build, data download, real engine and 200 matches worked
  (13–187 vs `first`, 1.6 s on 8 CPUs); the upload hung. Added a bucket check before
  the run, short timeouts, parallel upload and a time limit.
- 2026-12-14: Added docs/lessons-learned.md alongside this file; both load in every session.
- 2026-12-14: Imported into CLAUDE.md and listed by the session-start hook, so every
  session loads it.
- 2026-12-14: Competition data kept on the `kaggle-data` volume and downloaded once;
  `REFRESH_DATA=1` forces a fresh download.
- 2026-12-14: First version. Parallel runner, Linux engine setup, Railway run image,
  bucket upload/fetch, Railway project created. Not yet run on Railway.

- 2026-12-20. Trainer Desk supports review ranges and optional private V11.6 decision comparisons.
