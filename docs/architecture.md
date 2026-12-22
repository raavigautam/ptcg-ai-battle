# Architecture: how work and eval runs happen

A living document. **Any agent or person who changes how code is built, run, evaluated or
stored updates this file in the same commit** (see "Keeping this file current" at the end).
It describes how things run, not how the agent plays; game rules are in
[game-rules.md](game-rules.md), working rules in [CLAUDE.md](../CLAUDE.md).

Last updated: 2026-12-20 (Battery shared utility training), 2026-12-19 (isolated Battery proposals); 2026-12-19 (playbook experiments); 2026-12-19 (Battery transfer validation); 2026-12-19 (battery pilot); 2026-12-19 (ladder diagnostics); 2026-12-19 (Trainer Desk login throttling); 2026-12-19 (private Trainer Desk); 2026-12-19 (compact run reports and replay filters); 2026-12-18 (Trainer Lab artifact: one permanent link, a dataset per analysis, §6.5); 2026-12-18 (sub-v11.2 submitted, ref 60076607, `FROM_RUN=` submit run); 2026-12-18 (`scripts/build_v11_2.sh`: train the v11 encoder's value model, chain tables and move models on leaderboard data, stage 3, submit in one run; `build_submission.sh` drops pre-v11 modules from a v11.2 archive); 2026-12-18 (sub-v11.1 submitted from `agent/` with `submit.sh`, no stage 3 gate on the owner's call); 2026-12-18 (`kaggle_episodes.py --keep-input`, `tools/model_replay.py` re-runs the agent on leaderboard positions, §6.5); 2026-12-18 (sub-v11 submitted with `scripts/submit_v11.sh`); 2026-12-17 (v11 build, submit script, step 3b and 4 tooling; change log moved to architecture-changelog.md; RUN_CMD in its own process group; v11 step 0 and 3a tooling).

## 1. Why it's built this way

- The owner works from a phone. Nothing may depend on the laptop.
- The agent will use lookahead search, so eval runs are CPU-heavy: thousands of games at
  seconds each. A phone, or the Claude cloud session, is the wrong place for that.
- Compute should cost money only while a run is going.
- The engine, card data and sample code are licensed for competition use only. They must
  never be committed, baked into an image, or put anywhere public. They are kept only on
  the owner's private Railway volume (and a laptop's git-ignored `data/`).

## 2. The pieces

```
  Owner (phone, Claude app)
        |  asks in chat: "run agent vs first, 2000 matches"
        v
  Claude cloud session  -------- git push --------->  GitHub
  (control plane)                                     raavigautam/ptcg-ai-battle
   - edits code, runs pytest/ruff                     branch railway-runs (for now)
   - drives Railway via the Railway connector               |
   - reads results from Railway logs                        | Railway builds from it
        |                                                    v
        |  set RUN_CMD, deploy, read logs        Railway project "ptcg-ai-battle"
        +--------------------------------------> ┌────────────────────────────────┐
                                                 │ service eval-runs (run-once)   │
                     Kaggle  <-- data download --│  railway/Dockerfile            │
                     (first run, or refresh)     │  railway/entrypoint.sh         │
                                                 │  volume kaggle-data -> data/   │
                                                 │         | upload logs+replays  │
                                                 │         v                      │
                                                 │ bucket eval-results (S3)       │
                                                 └────────────────────────────────┘
```

| Piece | What it does | What it never does |
|---|---|---|
| **Claude cloud session** | Writes code, runs fast checks (pytest, ruff), commits, pushes when the owner approves, starts Railway runs and reports results | Run heavy evals; hold Kaggle data or secrets |
| **GitHub** | Source of truth for code. Railway builds from it | Hold `data/`, replays, logs, secrets |
| **Railway `eval-runs`** | Builds the image, gets Kaggle data from its volume (downloads it the first time), plays matches, analyses replays, uploads results, exits | Stay running between jobs; serve traffic |
| **Railway `kaggle-data` volume** | Private 1 GB disk at `/app/data` on `eval-runs`: the competition data, downloaded once | Hold results; be shared or made public |
| **Railway `eval-results` bucket** | Keeps every run's `logs/` and `replays/` | Hold competition data |
| **Kaggle** | Competition data (downloaded per run), submissions, leaderboard | — |
| **Gemini API** (strategy reviewer, opponent builder) | Called once at the end of a run by `tools/strategy_review.py` (reads lost games, rules and card text, proposes rule changes) or `tools/opponent_builder.py` (proposes opponent decks for the ladder pool) | Edit code; run during a Kaggle game (the submitted agent stays offline) |
| **CI (GitHub Actions)** | `ruff` + `pytest` on push/PR, no `data/`; on PRs, `tools/check_docs.py` fails if a change skips its doc | Play real games |

## 3. Lifecycle of one run

1. **Code is on GitHub.** The run uses whatever commit Railway builds (see §6.2).
2. **Agent sets `RUN_CMD`** on `eval-runs` and starts a deployment.
3. **Railway builds** `railway/Dockerfile` with the repo root as context: Python 3.11-slim,
   `requirements.txt`, the repo minus `.dockerignore` (no `data/`, logs, replays, secrets).
4. **Container starts** `railway/entrypoint.sh`:
   1. Fails fast (exit 2) if `RUN_CMD` or the Kaggle credentials are missing.
   2. Uses the competition data already on the volume (`data/`, mounted from
      `kaggle-data`) and prints when it was downloaded. If it's missing, or
      `REFRESH_DATA=1`, it wipes `data/` and downloads again with `KAGGLE_API_TOKEN`
      (`scripts/download_data.sh`), then stamps the time in `data/.downloaded_at`.
      Credentials are checked for presence only, never printed.
   3. `scripts/build_engine.sh` copies the official Linux `libcg.so` into `data/local/cg`,
      and compiles the engine seed shim `data/local/rd_shim.so` (`tools/engine_seed/rd_shim.c`,
      local evals only) with the image's gcc.
   4. If `S3_BUCKET` is set, checks the bucket (`upload_results.py check`): prints bucket
      name, endpoint host and whether the keys are set (never their values), and exits 3 if
      it can't reach it, so a long run can't fail only at the end.
   5. Prints the CPU count it may use, a run id (`<UTC time>_<deployment id>`), and runs
      `RUN_CMD`, teeing output to `logs/console.log`.
   6. Builds replay viewer pages for each replay folder (`tools/replay_pages.py` ->
      `reports/<run>/`); a failure here never fails the run.
   7. Write logs/summary.md and logs/metrics.json via railway/run_report.py. Keep full runs.jsonl private. The summary covers command status, revision, elapsed time, match scores, reliability, paired uncertainty when available, and flags in saved losses. Filter a replay index by flag to open the first matching decision. Flags are review leads. Read the summary first via Railway MCP. Check final upload separately.
   5b. While `RUN_CMD` runs: checkpoints `logs/` and `reports/` every `CHECKPOINT_MIN` minutes and on SIGTERM.
   8. Uploads `logs/`, `replays/` and `reports/` to `runs/<run id>/` in the bucket: 16 files
      at a time, 10 s connect timeout, 3 attempts, and a 20-minute hard limit. Then uploads
      `index-private.html` per viewer (game links are private links valid 7 days) and prints
      `Replay viewer (private link, valid 7 days): <url>`.
   9. Exits with `RUN_CMD`'s exit code (1 if the upload failed).
5. **Container stops.** Restart policy is Never, so compute billing stops. The data stays
   on the volume for the next run.
6. **Agent reads the result** from the deployment logs and reports to the owner.

Inside the run, `tools/run_matches.py --workers 0` plays one match per task across all
CPUs the container may use (cgroup quota respected). Each worker process loads its own
engine, because the engine keeps one game in global state. With `--seed S`, match `m`
reseeds `random` with `S*1_000_003 + m`, so results don't depend on the worker count. The
engine's own shuffles and coin flips use `std::random_device`, and its Python API takes no
seed; `--engine-seed E` seeds them anyway (local evals only, never in a submission):
`tools/engine_seed/rd_shim.c`, loaded before the engine, replaces
`std::random_device::_M_getval()`, and `tools/seeded_engine.py` feeds it a seed only around
`battle_start` / `battle_select` (agents' own searches keep real entropy). Matches 2k and
2k+1 get the same seeds with seats swapped, and the summary adds the paired win rate with
a pair-based margin. Each worker first checks that the same seed replays the same game and
stops the run if not.

## 4. Where data and secrets live

| Thing | Lives in | Notes |
|---|---|---|
| Code | GitHub | |
| Competition data (engine, cards, sample) | Railway volume `kaggle-data` (private, attached to `eval-runs` only) | Licensed. Never in git, image, bucket or chat |
| `KAGGLE_API_TOKEN` | Railway variable on `eval-runs`, sealed | Entered by the owner in the Railway app. Never in chat or git |
| `GEMINI_API_KEY` | Railway variable on `eval-runs`, set by the owner (Google AI Studio key) | Never in chat or git. Owner OK'd sending game data and card text to Gemini (2026-12-14) |
| Bucket credentials | `eval-results`, referenced by `eval-runs` as `S3_*` variables | Reference variables, so no value is copied anywhere |
| Run results (summaries, replays, console) | Bucket `runs/<run id>/` | Replays hold card ids and game states, not licensed code |
| Replay viewer pages | Bucket `runs/<run id>/reports/<run>/` | Show card names (licensed): opened only through private 7-day links; never published |
| Local outputs | `logs/`, `replays/`, `runs/`, `dist/` | Git-ignored |

**Consequence for analysis:** tools that print card names (`narrate.py`,
`analyze_losses.py`) need `data/`. Only Railway runs have it. So replay analysis runs on
Railway too, as part of `RUN_CMD`, and its output is read from the logs (§6.3).
The Claude cloud session holds no bucket keys, but its environment ("Kaggle - Pokemon
battle") allows the bucket hosts `t3.storageapi.dev` and
`eval-results-j7fpqdfk-lbi.t3.storageapi.dev`, so it can open any private link a run
prints (viewer pages, and replays through them). `tools/fetch_runs.py` needs the keys, so
it runs on Railway or a machine that has them.

## 5. Eval stages: where each runs

| CLAUDE.md stage | Where | How |
|---|---|---|
| 1. Saved-position tests | Cloud session + CI | `pytest -q` (engine tests skip without `data/`) |
| 2. Paired SPRT vs previous best | Railway | `run_matches.py A B -n 2000 --workers 0 --seed S --engine-seed S` (paired, seeded; even `-n`). SPRT stopping rule: **not built yet** |
| 3. Kaggle environment check | Railway (or laptop Docker) | `./scripts/build_submission.sh && python tools/kaggle_env_match.py first -n 200`, then `random`. Plays the built archive through Kaggle's `kaggle_environments` `cabt` (its own bundled engine). One process, about 0.4 s per match. Writes replays in the runner's format (`--replays all`), so the viewer and `analyze_losses.py` work on Kaggle's games too (no move reasons: Kaggle runs the agent itself). Gate before submitting, not for A/B |
| 4. Ladder before submitting | Railway | First version: `./scripts/ladder.sh` plays the agent against every deck in `decks/pool/` (real leaderboard decks + Gemini-built ones, see §6.8), each piloted by `agents/pilot` (first options) or, with `PILOT=search`, `agents/search_pilot`; `SET=real` for the real decks only. It ends with `tools/ladder_calibration.py` (v2's ladder vs Kaggle results). Run it for the candidate and for the previous best (`AGENT=agents/v2`). Not trusted until a pilot passes calibration; no TrueSkill rating yet |
| 5. Kaggle leaderboard | Kaggle | From Railway: `RUN_CMD` = `./scripts/submit.sh '<message>' && kaggle competitions submissions -c the-pokemon-company-ptcg-ai-battle-challenge-playground \| head -6`, on the merged `main` commit, only with the owner's go-ahead. Record it in `evals/submissions.md` |

## 6. Agent playbook

For a Claude session asked to run an eval. Use the Railway connector tools.

### 6.1 IDs

| Name | ID |
|---|---|
| Workspace | `ca4b5f51-c4a3-4420-a42d-a3a1a08e9b1b` |
| Project `ptcg-ai-battle` | `cdcb2e7c-16f2-4592-8bb4-2a7e84b37cef` |
| Environment `production` | `33314e8a-1462-4a87-9145-2aa5e640a165` |
| Service `eval-runs` | `cb860cc0-8692-4069-b8bc-a1e6939c4ea6` |
| Bucket `eval-results` | `1e1dc51c-b30c-49c9-8ceb-aaf19d94bdcc` |
| Volume `kaggle-data` (mounted at `/app/data`) | `40fb8024-0e40-4328-adbe-5b93db7add94` |

### 6.2 Start a run

1. Make sure the code to test is committed and pushed (push only with the owner's OK).
2. Set `RUN_CMD` with `set-variables`, `skipDeploys: true`. Examples:
   - `python tools/run_matches.py agent first -n 2000 --workers 0`
   - stage 3 (Kaggle's environment):
     `./scripts/build_submission.sh && python tools/kaggle_env_match.py first -n 200 && python tools/kaggle_env_match.py random -n 200`
   - rule build-up A/B (every `AGENT_OFF` rule alone vs `agents/v2`, about 40 s per 2000
     matches on 8 CPUs): `./scripts/rule_buildup.sh` (`N`, `RULES`, `OPP`, `AGENT` override; `AGENT` = a folder with `main.py` + `deck.csv`, to test another deck)
   - analysis in the same run:
     `python tools/run_matches.py agent first -n 2000 --workers 0 && python tools/analyze_losses.py replays/*`
3. Start the run with the connector's `redeploy`, passing `commitSha` (the full 40-character
   SHA of the pushed commit to test) or `latestCommit: true`. This builds that commit with
   the current settings, like the dashboard's "Deploy Latest Commit".
   - Pushes don't start runs, and neither does `connect-service-source`: both are marked
     SKIPPED by the watch pattern `__no_auto_deploy__`.
   - A plain `redeploy` (no `commitSha`/`latestCommit`) reuses the last build: only for
     rerunning the same code.
   - Starting a run replaces any deployment still running; Railway marks the old one REMOVED.
4. Tell the owner what is running, on which commit, and roughly how long it should take.

### 6.3 Follow and report

- `get-logs` on the deployment (filter `-"%]"` hides progress lines): progress lines `[done/total pct] A w-l-d ...` about every
  5%, then the summary line(s) and `Uploaded N files to runs/<run id>/`.
- Report: win rate with its 95% margin, errors A/B (must be 0), fallbacks (must be 0),
  ms/move mean and max, matches, workers, wall time, run id.
- The log says `Using stored competition data, downloaded <time>` or
  `Competition data downloaded <time>`. Mention the data date when reporting.
- Exit code 3 = bucket check failed; the log line says why.
- Exit code 2 = missing `RUN_CMD` or Kaggle token. Kaggle 401/403 = token expired or rules
  not accepted. `Upload failed` = bucket variables wrong.

### 6.4 Debugging games

- Runs should save every game: `--replays all` (default is losses only).
- The run log ends with `Replay viewer (private link, valid 7 days): <url>`. Give the owner
  that link: an index of every game (filter won/lost/mistake), each game with both 60-card
  decks, the result, and a step-through of every decision (boards, hand, legal moves, the
  chosen move and reason, mistake tags, final board).
- The cloud session can open the same link (Playwright) to check a game before discussing it.
- Text versions, on Railway: `tools/analyze_losses.py replays/<run>` (tag counts) and
  `tools/narrate.py <replay>` (one game). For an older run, prefix
  `python tools/fetch_runs.py get <run id> &&` and use `runs/<run id>/replays/<run>`.

### 6.5 Reading leaderboard games

Kaggle keeps every episode our submission plays on the leaderboard. Only Railway has the
Kaggle token, so download them there:
`RUN_CMD` = `python tools/kaggle_episodes.py <submission id>` (ids in `evals/submissions.md`;
`--limit N` for the newest N). For each episode it saves Kaggle's replay JSON and our
agent's logs under `logs/kaggle_episodes/<sub>/`, writes `episodes.jsonl` (opponent, seat,
result, our final status, game score, opponent deck), and rebuilds every game into
`replays/<stamp>_kaggle-ladder-<sub>/`, so the viewer link and `analyze_losses.py` work on
real leaderboard games against real opponents' decks. All of it lands in the bucket with
the run and stays there for later analysis. `python tools/ladder_health.py logs/kaggle_episodes/<sub>`
(same run) lists each episode's final statuses, Kaggle error fields, our time left per game, odd
results (0-0, games with no decisions) and any problem lines in our agent's logs.

**Did the agent act on its model? (re-run).** Leaderboard replays hold no move reasons or predictions. Download
with `python tools/kaggle_episodes.py <sub> --keep-input` (keeps each observation's search input; replays are much
larger), then `python tools/model_replay.py replays/*kaggle-ladder-<sub> [--lost-only]` feeds every one of our
decisions, match by match, to a fresh copy of `agent/` at full budget (one match per CPU; ~1.5 h for 73 matches on
8 CPUs) and writes `logs/model_replay/<name>.jsonl` (played / policy / re-run move, the whole-turn search's
candidates and means, the chain's forecast per turn joined with what happened) and an interactive page
`reports/artifacts/model_replay/<name>.html` (`tools/model_replay_view.py`: numbers and move kinds only, no card
data). End the `RUN_CMD` with `python railway/upload_results.py checkpoint "$RUN_ID"` to print the page's private link.

**The Trainer Lab's permanent link.** The owner keeps one link for every analysis: the Claude artifact **Trainer Lab**
(slug `5a3fc51f-a10f-40c0-9228-7ec87e20319d`, https://claude.ai/artifact/C9NaDGJteVXtBdxp2nTYRJ, private to the owner).
It is the same page with a dataset picker: `index.html` + `lab.js` + `datasets.json` + one `data/<id>.json` per analysis
(numbers and move kinds only, no card data, so it may live outside the bucket). To add an analysis: download the run's
`model_replay/*.html` (or `.jsonl`) from its private link, `python tools/model_replay_view.py <file> --lab reports/lab
--id <id> --label "<picker name>" --note "<line>"` (keep the earlier `reports/lab/data/` files; if the folder is gone,
rebuild each dataset from its page, which embeds its data), then republish the artifact from files in patch mode with
the new `data/<id>.json`, `datasets.json`, and `index.html` / `lab.js` if the page changed. The replay viewer (card
names) stays on private 7-day bucket links.

### 6.6 Strategy review (Gemini)

Append to `RUN_CMD`, after the matches:
`python tools/strategy_review.py replays/<run folder> [--max-games 12]`, e.g.
`python tools/kaggle_episodes.py 59849224 && python tools/strategy_review.py replays/*kaggle-ladder*`.
It narrates the lost games, adds the mistake tags, card text, `agent/main.py`,
`docs/deck.md` and `docs/game-rules.md`, and asks Gemini (`GEMINI_MODEL`, default
`gemini-flash-latest`, set as a Railway variable; Pro models need billing on the key) for loss causes with game and turn, and ranked rule changes, each with a
saved-position test. The answer is printed as a `===== GEMINI RECORD docs/gemini/<name>.md` block in the log
(card-text quotes removed, `tools/gemini_record.py`) and saved to `reports/gemini/` and
`reports/strategy/<stamp>.md`. After upload the run prints a private link to each record;
**the session downloads each record from its link and commits it to `docs/gemini/`** (the
log copy can be out of order; `python railway/upload_results.py gemini-links <run id>`
prints links for an older run); the full prompt and raw response go to
`logs/strategy_review/<stamp>/` (trace). `--dry-run` builds the prompt without calling
Gemini. Advice only: a Claude session or the owner turns proposals into tests and code,
and they pass the eval stages like any change. A 404 prints the models the key can use.

**Analyst and manager (owner's design).** Two models, two jobs. The analyst,
`strategy_review.py --model gemini-flash-latest`, gets everything (narrated lost games,
card text, rules) plus our documented findings (`--docs evals/error_analysis/<file>.md`)
and writes the detailed review, including a "Documented findings checked" table;
`--label sub-v2` names its record. The manager, `tools/manager_review.py` (default
`gemini-4-hydrogen`, `GEMINI_MODEL_MANAGER` to change), gets only the analysts' records,
our docs (`evals/submissions.md`, `evals/README.md`, `docs/deck.md`, `--docs`), CLAUDE.md's
spec and eval stages, lessons learned, and the narration of the `--spot-check N` (default
4) games the records cite most. It gives a verdict on every finding (confirmed / plausible
/ rejected / needs evidence), ranked next steps with who, eval stage and success check,
and decisions for the owner. Its prompt has no card list and few games, so the slower
model answers in time (Hydrogen timed out at 600 s on a 97k-token review). Example:
`python tools/strategy_review.py replays/*ladder-59860137 --model gemini-flash-latest --label sub-v2 --max-games 20 --docs <doc> ; python tools/manager_review.py --records reports/gemini/*strategy-review* --replays replays/*kaggle-ladder-* --docs <doc>`.
Both records are committed to `docs/gemini/` like any other. Gemini calls retry HTTP
429/500/503 after 65 s, then 130 s (the free tier allows 250k input tokens per minute per
model; keep one review under ~200k tokens, about 30 games).

### 6.8 Opponent pool (ladder decks)

Spec: test the agent against the decks it will meet on the leaderboard, not only `first`.
- **Real decks:** Kaggle replays hold each player's full deck. After
  `tools/kaggle_episodes.py <sub>`, `python tools/opponent_pool.py logs/kaggle_episodes/*/episodes.jsonl --print`
  adds every distinct opponent deck to `decks/pool/` (card IDs, `pool.json` records the
  source). `--print` puts each list in the log as `DECK <file> <ids>` so a Claude session
  can commit it.
- **Projected decks (opponent builder):** `python tools/opponent_builder.py --decks 6 --print`
  sends the real decks, their card text and a one-line summary of every other card to
  Gemini (`GEMINI_MODEL_BUILDER`, default `gemini-flash-latest`), which proposes completed
  versions of the archetypes we've met and other strong archetypes. Code accepts a deck
  only if all 60 cards resolve with at most 4 copies (`deck_check.py` rules) and the engine
  plays it with 0 errors (`agents/pilot` vs `first`). Trace in `logs/opponent_builder/<stamp>/`;
  `--dry-run` prints the prompt size without calling Gemini. Its answer is recorded the
  same way as a strategy review (`GEMINI RECORD` block, committed to `docs/gemini/`).
- **Pilot:** pool decks are played by `agents/pilot` (always the first options, like
  `first`). The first ladder showed this is far too weak: v2 beat 22 of 30 decks 96–100%
  but went 8–17 against them on Kaggle. Kaggle's own simulator can't help (same engine,
  only `random` and `first`). `PILOT=search` plays them with `agents/search_pilot`, which
  searches every option through the engine's forward model
  ([record](../evals/2026-12-14_search-pilot.md)). `ladder.sh` ends with
  `tools/ladder_calibration.py`, which checks v2's ladder results against its real Kaggle
  result per deck; until a pilot passes it, don't judge agents on the ladder.
- **Held out:** set `"held_out": true` in `pool.json` for one or two real decks; never look
  at their games while tuning. `ladder.sh` labels them.

### 6.9 Rules

- Never print, echo or read back secrets. `get-service-config` shows variable names only;
  prefer it over `list-variables`, which can return values.
- Don't change restart policy, watch patterns, vCPU limits or the volume without the
  owner's OK; they control cost.
- **Refreshing data:** when Kaggle announces a data or engine update, set `REFRESH_DATA=1`
  for exactly one run, then delete the variable. Left on, it re-downloads every run.
- Don't commit anything from `data/`, `logs/`, `replays/`, `runs/`.
- Record every run that informs a decision (SPRT result, ladder, error analysis) in
  `evals/`, with its run id.

## 7. Cost

- A full-budget v7 game spends ~70–76 s searching (step 4): 400 paired matches ≈ 1,000 games
  ≈ 2–3 hours on 8 CPUs. Use `SEARCH_BUDGET_SCALE` for anything but the ship-gate confirmation.
- A search agent costs far more per match than a rule agent: `agent/` with search probes at
  a fifth of their budget (22 ms per move) took 1,046 s for 2,000 matches on 8 CPUs, against
  15 s for v6. Run search A/Bs with a small `SEARCH_BUDGET_SCALE` and `--engine-seed`, and
  keep full-budget runs to a few hundred paired games.

- `eval-runs` is billed for vCPU and memory only while a deployment runs. Cost ≈ vCPUs ×
  minutes. `--workers 0` uses all vCPUs given, so a bigger limit finishes sooner at about
  the same total cost.
- The `kaggle-data` volume (1 GB) is billed for its size all month, even with no runs.
  It can grow, never shrink.
- The bucket is billed for storage. Old replays can be deleted or expired with a lifecycle
  rule.
- Builds take build minutes; avoid needless deploys.
- Check spend with the connector's `get-bill`.
- A strategy review is one Gemini call of roughly 50–150k input tokens (about 12 lost
  games plus rules and card text). The free tier may let Google use the data; billing on
  the AI Studio project avoids that and costs cents per review.

## 8. Status and open questions

| Item | Status |
|---|---|
| `--workers` runner | Done. Tested with a stand-in engine (same results at 1/2/4 workers) |
| Linux engine setup | Done. Works with the real `libcg.so` on Railway |
| Run image + entrypoint | Done. Builds and runs on Railway |
| Upload / `tools/fetch_runs.py` | Done; both use short timeouts and 16 parallel transfers. Fetch tested on Railway |
| Replay viewer (`tools/replay_pages.py`) | Done. Works on real Railway runs (100 matches, 222 game pages); phone layout checked with Playwright |
| Railway project, service, bucket, variables | Created. `KAGGLE_API_TOKEN` set by owner |
| Data volume `kaggle-data` + `REFRESH_DATA` | Created; script paths tested locally with a stand-in engine |
| Bucket variable names | Confirmed by the bucket check: `BUCKET`, `ENDPOINT`, `REGION`, `ACCESS_KEY_ID`, `SECRET_ACCESS_KEY` |
| Code on GitHub | On `main`: PRs merged through 2026-12-18 (latest: PR #56, sub-v11.2's shipped models and records) |
| First real run | 2026-12-14: second attempt passed end to end (see change log); first attempt's upload hung, fixed |
| Rule switches + build-up A/B | Done: `AGENT_OFF` (test-only) switches each v3 rule; `scripts/rule_buildup.sh` plays each alone vs `agents/v2`. First run on `c8e8400` |
| Opponent pool + ladder (first version) | Built and run: 29 decks committed in `decks/pool/` (23 real, 6 Gemini; 2 held out). The first-option pilot is too weak to match the leaderboard; no TrueSkill rating |
| Search pilot (deck-agnostic opponent) | Built (`agents/search_pilot`); with v7's shared generic rollouts (run `20261215-075846_8444104c-ad94-4f`) v2 averages 61.8% on the real decks (old pilot 72.9%, Kaggle 26%), ranking score 0.69: ranking passes, mean doesn't. Next: search multi-card picks, more rollouts on key turns ([record](../evals/2026-12-15_v7-step2.md)) |
| Seeded engine, paired matches | Done and validated (run `20261215-062553_5f9bc79c-3939-4d`): seeded runs reproduce exactly, searches don't shift the game's randomness; pairing narrows little with different decks (±2.0% vs ±2.1%), expected to pay for same-deck A/Bs. Linux only (not the Intel Mac build) ([record](../evals/2026-12-15_seeded-engine.md)) |
| SPRT stopping rule | Not built |
| Policy prior (v9) | Mode A retrained with multi-card picks (run `20261216-075911_7b7fa5a5-8547-4e`, ~2 h 20 min: data 9 minutes, 57 epochs of ~2.4 min, early stop): `agent/policy_weights.npz` committed; smoke 78–22 vs `first`, 66–34 vs v8 (policy alone 63–37, 47–53). Built: `tools/train_deck_policy.py` (Mode A + Mode B), replays carry search records; Mode B not yet run ([record](../evals/2026-12-16_v9-build.md)) |
| Search in the submitted agent (v7) | Step 3 passed (run `20261215-091902_cace6e0e-d3e2-47`): stage 3 at full budget 0 errors, worst game 36 s; small-budget A/B +4.8 vs v6 ([record](../evals/2026-12-15_v7-step3.md)). Step 2 done: v6 as a stateless search policy, shared rollouts ([record](../evals/2026-12-15_v7-step2.md)). Step 0 passed in Kaggle's env (run `20261215-054502_8f5542bc-9570-42`): 0 errors, ~2 ms per branch; the agent's `libcg.so` is a separate copy from the env's ([record](../evals/2026-12-15_v7-smoke.md)) |
| Kaggle env check (stage 3) on Railway | Image has `kaggle-environments` 1.33.3 and `rsync`; see §5 |
| Submitting from the cloud | Done from Railway: sub-v1 (ref 59849224) and sub-v2 (ref 59860137) and sub-v3 (ref 59878555) and sub-v4 (ref 59885345) and sub-v5 (ref 59888393) and sub-v6 (ref 59901904) and sub-v7 (ref 59926371, v7 search agent) and sub-v8 (ref 59939638, v8 learned value) and sub-v9 (ref 59971994, v9 policy prior, Ogerpon / Kangaskhan deck) and sub-v9.1 (ref 59979005, deck-specific value model, packed from `agents/v9_1`) and sub-v9.2 (ref 59979772, v9.1 without search, `agents/v9_2`) and sub-v11 (ref 60040664, Mega Lopunny ex, `RUN=<step 3a run> ./scripts/submit_v11.sh`) and sub-v11.1 (ref 60057220, `v11_bundle.py check && submit.sh`, **no stage 3 gate**, owner's call) and sub-v11.2 (ref 60076607, `FROM_RUN=<training run> ./scripts/build_v11_2.sh`) and sub-v11.3 (ref 60086775, models in `agent/`, build + stage 3 + `submit.sh` in one `RUN_CMD`), the others gated by stage 3 `--fail-on-error` in the same `RUN_CMD`. Tags can't be pushed from the cloud session |
| Which branch Railway follows long-term | Runs build a given commit (`redeploy` + `commitSha`), from any branch; use `main` for anything that informs a submission |
| Region | Service runs in `ams`, bucket in `sjc`. Fine for now; co-locate if uploads get slow |

## 9. Keeping this file current

Update this file in the same commit as any change to: what runs where, the run lifecycle,
Railway settings or IDs, variables, where data or secrets live, eval stages, or costs.
Move items in §8 as they change, bump "Last updated", and add a line to the change log
([architecture-changelog.md](architecture-changelog.md)).

### Change log

Kept in [architecture-changelog.md](architecture-changelog.md) (newest first), so sessions don't load
it on start. Add each change's line there, in the same commit as the change.

## Personal Trainer Desk

The separate [Trainer Desk](../dashboard/README.md) Railway service reads
eval-results via the five S3 variable references from eval-runs. Only the
dashboard receives DASH_PASSWORD. Keep its GitHub watch pattern disabled.
The app writes owner reviews exclusively under reviews/v1/, outside runs/.
Bucket credentials may have wider access. Treat the exported feedback as
private evaluation candidates. Review manually before using any as labels.

Trainer Desk / shows the pinned Dec 19 public ladder audit. /runs keeps
all run history and /health/<run> computes that run's scorecard on Railway.
A background startup check renders the audited data and logs aggregate counts
only. See [metric definitions](strategy/trainer-diagnostics.md).

## Battery pilot

Run `timeout -k 10s 1800s python -u tools/battery_pilot.py` from a clean
Railway image. Builds the numeric card table and copies agent/ under dist/.
Only deck and policy weights vary. See [pilot plan](strategy/v11.4.md).
The normal run report includes game counts from logs/battery-pilot.json.
The timeout excludes replay rendering and upload.

Battery candidates prepared by tools/battery_pilot.py carry a build-only
battery-policy.txt with the donor ID. For this exact list the bundle check
verifies the registry, donor file and candidate policy bytes against the
repository donor. Packaging excludes the marker. Build from the specific
candidate folder via SRC after the paired gate. The default agent still
points at V11.3. Use a separate clean job for full-budget tests, with
AGENT_OFF and SEARCH_BUDGET_SCALE unset. Never submit a pilot archive.

## Trainer Desk experiments

One authenticated service, one process and a single background executor.
POST /experiments accepts only matched or pilot. Each job reads compressed
replays from a fixed run, checks the game count and stores progress every ten
games at experiments/battery-v1/<plan>.json. Repeating replaces that plan's
last report. The first deployment starts matched once if no status exists.
A stopped worker leaves an interrupted job that the owner can retry. Keep
one worker and one replica. The page refreshes while active. Completion
notifications are in-app. No Railway or Kaggle control credentials required.

Run `timeout -k 10s 1800s python -u tools/battery_challenge.py` on
eval-runs. The script reads the previous Battery pilot from eval-results,
identifies Gardevoir attack IDs from repeated observed transitions and
stages a temporary entrypoint under dist/. Source agent/ remains frozen.
The two benchmark arms share opponent, time budget, policy weights and
engine seeds. Read logs/playbook-check.json for rates and a descriptive
paired bootstrap, plus logs/summary.md and logs/battery-pilot.json.

### Trainer Desk sequence review

Owner notes remain in reviews/v1 and retain the original end-step key.
An optional zero-based start identifies an earlier own decision. Existing
notes default to one step. The private Railway job tools/battery_review.py
checks match history against saved replays and writes display data under
review-audits/v116/<run>/<group>/<stem>.json for the two reviewed games.
No owner text is copied into the display data. Candidate and control proposals
use observed histories. Search reruns have a four-second decision budget
and remain unavailable for setup or missing inputs. No automatic retraining.

### Battery shared utility training

Run `PYTHONPATH=.:tools timeout 2640 python -u tools/train_battery_damage.py`
on eval-runs. Rebuild public V11.5 matches in temporary storage, split
by episode, simulate targets and upload private logs/battery-* artifacts.
Use tools/battery_shared.py with the resulting weights for isolated staging.
No agent files or service defaults are promoted by this job.

## Public repository checks

Keep raw API responses in api_responses/ and exports in api_exports/. Use private runtime variables for credentials. Never commit signed URLs or review exports. Install pre-commit and Go locally, then run `pre-commit install` in each clone. CI also scans reachable Git history with Gitleaks and suppresses findings in public logs. Run `gitleaks git --redact --log-opts="--all" .` privately to investigate a failure. Revoke exposed credentials immediately. Ignoring files does not remove tracked data or history.
