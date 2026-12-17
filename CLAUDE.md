# CLAUDE.md

Working rules for this repo: a Kaggle agent that builds a 60-card deck and plays the
Pokémon TCG on the competition's cabt engine. See README.md for setup and layout.

**Method:** this project follows the `llm-product-builder` skill. Run
`/llm-product-builder:llm-product-builder` before starting a new feature, agent version,
deck change or eval-infrastructure change. The sections below are its rules adapted to
this game: spec first, log every game, error analysis before new metrics, code-based
evals, no regressions shipped.

## Docs every session follows

These are the project's source of truth. Every session reads and follows them, and keeps
them current in the same commit as the change they describe. The session-start hook
(`.claude/hooks/session_start.py`) repeats this list and shows the architecture doc's
last-updated line and open items.

| Doc | Covers | When |
|---|---|---|
| This file | Working rules, spec, eval stages, submissions | Always |
| `docs/architecture.md` (imported below) | What runs where: cloud session, GitHub, Railway eval runs, data and secrets, the agent playbook for runs | Always; update with any change to runs, Railway, data, secrets, eval stages or costs |
| `docs/lessons-learned.md` (imported below) | Surprises and mistakes, so no session repeats them | Always; add an entry in the same commit whenever something surprising costs time |
| `docs/architecture-changelog.md`, `docs/lessons-archive.md` | The architecture change log; older lessons (v1-v8 agent rules, Gemini). Not loaded on start | Add each architecture change's line to the change log; read the archive when working on those parts |
| `docs/game-rules.md` | Game and match rules, checked against the engine source | Agent logic, deck, match runner |
| `docs/strategy/` | One strategy doc per agent version (`vN.md`): deck, game plan, rules, matchups, tests, status | **Before starting or changing an agent version**: no doc for the version, no code (see below) |
| `docs/deck.md` | The deck the agent starts with, candidate decks and how each is meant to play | Deck changes and the play rules for a deck; update with any change to `agent/deck.csv` |
| `railway/README.md` | Railway setup and starting runs by hand | Railway work |
| `evals/error_analysis/` | Past error analyses, one file each | Before changing the agent |
| `docs/gemini/` | Every Gemini answer (strategy reviews, opponent decks), one file per call | Commit each new one from the run log in the same session |
| `evals/README.md` | Index of every agent version, deck, A/B result, submission and review | Before changing the agent; add a row with every new record |

**Enforced:** `tools/check_docs.py` fails CI on a pull request, and warns a Claude session
before it stops, when a change skips its doc: the deck (`agent/deck.csv`, `decks/`) needs
`docs/deck.md`; runs and infrastructure (`railway/`, `scripts/`, the runner, the
Kaggle-env check, upload/fetch, CI) need `docs/architecture.md`; `agent/main.py` needs a
record under `evals/`. Put `docs: none needed` in a commit message when no doc change is
right.

**Strategy doc first (owner's rule, 2026-12-14).** Every agent version has a strategy doc,
`docs/strategy/vN.md`, before it is built. Work in `agent/` builds the next version
(highest frozen `agents/vN` + 1, so v7 now). If the doc is missing, stop and ask the owner
for it before writing agent code or changing the deck. A strategy doc is a plan, not
truth: check its card claims against the card data and its proposals through the eval
stages. `tools/check_docs.py` enforces it (no waiver). Details: `docs/strategy/README.md`.

New sessions start from `main`, so docs only reach them once merged there.

@docs/architecture.md

@docs/lessons-learned.md

## Spec

- **Deadline:** the Playground competition closes 2027-01-08 23:59 UTC.
- **Goal:** climb the Kaggle leaderboard. Kaggle rates submissions against each other,
  not against the starter bots.
- **Hard requirements:** never return an illegal move or crash (either one loses the whole
  best-of-3 match), and stay well inside the time budget: 600 seconds per agent per game,
  with no separate per-move limit (`kaggle_environments/envs/cabt/cabt.json`).
- **Match format:** best of 3. Seat 0 chooses whether to go first in games 1 and 3,
  seat 1 in game 2. Kaggle's starter bots are `random` and `first`.
- **Who decides what's good:** the repo owner, with the Kaggle leaderboard as the final
  judge. When intended behavior is unclear, ask; don't guess.

Error analyses go in `evals/error_analysis/`, one file per analysis.

## Licensing

The engine, card data and sample code in `data/` are licensed for competition use only.
Never commit them, copy them into `agent/` beyond what a submission needs, or paste them
into issues or PRs. `data/`, `dist/`, `logs/`, `replays/`, `runs/` and `kaggle.json` stay
git-ignored. Outside a laptop, the data lives only on the private Railway volume
(see `docs/architecture.md`).

## Start simple

Random legal moves → hand-written rules → lookahead search → learned policy (RL).
Move up a step only when evals show the current approach has stopped improving.
Assume the agent runs offline with no LLM or network calls during play; confirm against
the rules before relying on anything else.

The engine has a forward model for search (`cg.api.search_begin` / `search_step`), which
needs guesses for hidden cards. It's in the submitted `cg/` package; how to call it is in
`docs/game-rules.md` (Lookahead). It is also how the ladder's opponents should be played:
Kaggle's simulator only offers `random` and `first`, and a hand-written pilot only knows
one deck (`evals/2026-12-14_search-pilot.md`).

## Engine and local setup

- This Mac is Intel. The sample's `libcg.dylib` is Apple Silicon only, so local runs use
  the engine compiled by `./scripts/build_engine.sh` into `data/local/cg`. Submissions
  ship the official Linux `libcg.so` from the sample.
- Local match runner: `tools/run_matches.py A B -n N`. A game takes about 20 ms
  at random speed. It loads agents the way Kaggle does (see below).
- Reference check: `tools/kaggle_env_match.py first -n 200 --replays all` plays the built
  `dist/submission.tar.gz` through Kaggle's own `cabt` environment (it bundles its own
  engine). Runs on Railway (see `docs/architecture.md` §5) or in laptop Docker
  (`./scripts/docker.sh`). About 20× slower than the local runner. It agreed with the
  local runner within noise for v0 (7.8% vs 7.0%) and v1 (95.8% vs 97.0%).
- **How Kaggle loads `main.py`** (`kaggle_environments/agent.py`), which the agent must
  respect: it `exec()`s the source in an empty namespace (no `__file__` or `__name__`);
  the agent is the **last** callable defined in the file; the agent's folder is on
  `sys.path` only while the file loads, so all imports go at the top, never inside
  `agent()`; it calls `agent(obs, configuration)` with `configuration["__raw_path__"]`
  set to the file's path. `tests/test_agent.py` checks the first two.
- The engine's Python API takes no seed: every battle draws its shuffles and coin flips
  from `std::random_device`. For local evals, `run_matches.py --engine-seed S` seeds them
  anyway (a `random_device` shim loaded before the engine, `tools/seeded_engine.py`; Linux
  only, never submitted) and pairs matches 2k/2k+1 with seats swapped. A seeded run
  reproduces exactly, and agents' own searches don't shift the game's randomness
  (`evals/2026-12-15_seeded-engine.md`).

## Log every game

Every local match writes a replay under `replays/`: seed, decks, each game state, the
legal moves, the move chosen with the agent's reason, time taken, and the result.
A game with no replay can't be analysed.

## Error analysis before new metrics or features

1. Read 50+ lost games from replays.
2. Tag the reason for each loss in free text (missed knockout, wrong attacker, ran out of
   cards, bad energy attachment, deck matchup...). Group the tags and count them.
3. Fix the most frequent or most costly cause first.
4. Turn each diagnosed mistake into a saved-position test (see below).

Tools: `python tools/narrate.py <replay>` prints one game turn by turn with card names;
`python tools/analyze_losses.py replays/<run>` tags missed actions at the end of each of
A's turns and counts how games ended; `python tools/replay_pages.py replays/<run>` builds a
phone-friendly viewer of every game (decks, step-through, mistake tags). Railway runs build
it automatically and print a private link (see `docs/architecture.md`);
`python tools/strategy_review.py replays/<run>` asks Gemini for loss causes and rule
proposals (a second opinion on Railway, §6.6 there). Its proposals are leads: check each
against the games before acting on it. Write each analysis up in `evals/error_analysis/`.

Repeat this after each major change.

## Eval setup

Run these in order for every change to the agent or deck. A later stage only runs if the
earlier ones pass.

1. **Saved-position tests** (`pytest`, seconds). Stored game states with a known correct
   move, taken mostly from diagnosed losses. Deterministic. Any regression blocks the change.
2. **Paired SPRT against the previous best** (minutes). Both agents play the same shuffle
   seeds with seats swapped, so luck mostly cancels out: `run_matches.py A B -n 2000
   --workers 0 --seed S --engine-seed S` (even `-n`); report the paired rate and margin it
   prints. Pairing pays most when both agents play the same deck (with different decks it
   barely narrows the margin). A sequential probability ratio
   test (SPRT, as Stockfish's testing uses) stops once it is 95% confident either way.
   Default bounds: H0 = no improvement, H1 = +2–3% win rate; adjust as the agent matures.
3. **Kaggle environment check** (minutes). Run the built archive through
   `tools/kaggle_env_match.py` on Railway against `first` and `random`. Zero errors
   required, and win rates within noise of the local runner's. Its replays go through
   the same viewer and `analyze_losses.py`.
4. **Ladder run before submitting** (longer). Pool: starter bots, every tagged past
   version, and a few deliberately different styles and decks. Rate all agents with
   TrueSkill or Elo, as Kaggle does. A candidate must beat the previous best head-to-head
   and not fall noticeably against any part of the pool. First version: `scripts/ladder.sh`
   against `decks/pool/` (real leaderboard decks and Gemini-projected ones, played by
   `agents/pilot` or, with `PILOT=search`, `agents/search_pilot`); see `docs/architecture.md`
   §6.8. It ends with a calibration against v2's real Kaggle results; until a pilot passes
   it, ladder results are leads, not a gate.
5. **Kaggle leaderboard.** The final judge. Scores take time to settle, so compare
   versions only after enough games.

**Held-out opponents:** keep one or two opponents or decks in the ladder that are never
used while tuning, to catch overfitting.

**Diagnostics** (explain results, never pass/fail on their own): time per move (mean and
worst case against the limit), illegal or fallback moves (must be 0), game length, prize
cards ahead or behind over the game.

**Absolute vs comparative:** "good enough to submit?" means passing stages 1–4.
"Is A better than B?" means paired SPRT between A and B. Don't mix them up.

## Submissions

- Build with `./scripts/build_submission.sh`, submit with `./scripts/submit.sh "<message>"`.
- Submit from Railway (the token lives there): set `RUN_CMD` to
  `./scripts/submit.sh "<message>"` and redeploy the merged `main` commit
  (`docs/architecture.md` §6.2). Submit only with the owner's go-ahead.
- Record every submission in `evals/submissions.md` (Kaggle ref, commit, local results)
  and tag the commit `sub-vN` so each leaderboard entry maps to its code. The cloud
  session can't push tags; the owner adds them, or they stay in the log.
- Never submit a version that regressed on stages 1–4.

## Coding rules

- Restate the goal and success check before building a feature.
- Keep changes small and reviewable. Run `ruff check agent tests` and `pytest -q` before
  calling anything done.
- CI runs on a fresh checkout with no `data/`. Load the engine only when it's needed, and
  skip tests that need it when `data/` is missing, so CI stays green.
- Commit locally as you go. Push only when the owner asks.
