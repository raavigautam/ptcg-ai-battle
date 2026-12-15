# PTCG AI Battle

My entry for the Kaggle competition
[The Pokémon Company – PTCG AI Battle Challenge Playground](https://www.kaggle.com/competitions/the-pokemon-company-ptcg-ai-battle-challenge-playground):
an agent that builds a 60-card deck and plays the Pokémon Trading Card Game on the
competition's cabt engine.

## How a submission works

Kaggle expects a `submission.tar.gz` with these files at its root:

| File       | Purpose                                                        |
|------------|----------------------------------------------------------------|
| `main.py`  | The agent: gets the game state, returns a move                 |
| `deck.csv` | The 60-card deck the agent plays                               |
| `cg/`      | The engine's Python wrapper and Linux libraries (from the sample) |

`scripts/build_submission.sh` packs everything under `agent/` and adds `cg/` from
`data/` at build time, so the licensed engine never enters git.

Kaggle plays best-of-3 matches. Seat 0 chooses whether to go first in games 1 and 3, seat 1 in game 2.
Any invalid move or exception loses the whole match. Each agent has a 600-second time
budget per game, with no separate per-move limit.

Full game and match rules: [docs/game-rules.md](docs/game-rules.md). The deck, candidate decks and their strategy: [docs/deck.md](docs/deck.md).
How runs and evals work (cloud session, Railway, storage): [docs/architecture.md](docs/architecture.md).
What we've learned the hard way: [docs/lessons-learned.md](docs/lessons-learned.md).

## Repo layout

```
agent/            # what gets submitted (main.py, deck.csv, helper modules)
scripts/          # download data, build and submit
notebooks/        # exploration and experiments
docs/             # game rules
evals/            # error analyses and eval results (no licensed data)
tools/            # local match runner, Kaggle-env check (kaggle_env_match.py)
docker/           # Linux image with Kaggle's cabt environment
tests/            # quick checks on the agent; engine tests skip without data/
data/             # competition data, git-ignored (licensed, not for redistribution)
```

## Setup

```bash
uv venv --python 3.11 .venv && source .venv/bin/activate   # Kaggle CLI 2.x needs Python 3.11+
uv pip install -r requirements.txt

kaggle auth login              # browser sign-in, no token to copy
# Accept the competition rules on the Kaggle site first, then:
./scripts/download_data.sh
./scripts/build_engine.sh      # compiles the engine for this machine into data/local/
```

On Linux, `build_engine.sh` copies the sample's official `libcg.so` and, when gcc is installed, builds
`data/local/rd_shim.so` for seeded, paired local evals (`tools/run_matches.py --engine-seed S`; never submitted).
It is needed on Intel Macs, because the sample only ships an Apple Silicon
`libcg.dylib`. It needs Xcode's command line tools (clang).

## Local matches

```bash
python tools/run_matches.py agent first -n 200     # vs the "first" starter bot
python tools/run_matches.py agent random -n 200    # vs the "random" starter bot
python tools/run_matches.py agent path/to/other_agent_dir
python tools/run_matches.py agent first -n 2000 --workers 0   # one process per CPU
```

`--workers N` plays matches in N processes (`0` = all CPUs); each loads its own engine.
With `--seed`, results don't depend on the worker count.

Each run prints the match win rate with a 95% margin, errors, fallback moves and time
per move. It appends a summary to `logs/runs.jsonl` and saves gzipped replays of
agent A's lost games to `replays/<run>/` (`--replays all|losses|none`). Both folders
are git-ignored.

## Reading replays

```bash
python tools/narrate.py replays/<run>/m0003_g1_aseat0.jsonl.gz   # one game, turn by turn
python tools/analyze_losses.py replays/<run>                     # tag and count A's losses
python tools/replay_pages.py replays/<run>                       # phone viewer -> reports/<run>/index.html
python tools/deck_check.py decks/metal_toolbox.txt --games 50   # deck list -> card IDs, then play it (needs data/)
```

Run with `--replays all` to keep won games too. Railway runs build the viewer and print a
private link to it.

Card names come from `data/` when these tools run. Write-ups go in `evals/error_analysis/`.

## Check against Kaggle's real environment

On Railway, set `RUN_CMD` to
`./scripts/build_submission.sh && python tools/kaggle_env_match.py first -n 200 --replays all`
(see `docs/architecture.md` §6.2). On a laptop, in Docker:

```bash
./scripts/build_submission.sh
./scripts/docker.sh python tools/kaggle_env_match.py first -n 100 --html 1
```

`--replays all|losses|none` saves games in the local runner's replay format, rebuilt from
Kaggle's step log, so the replay viewer and `analyze_losses.py` read them.

This plays the built archive through Kaggle's own `cabt` environment and official
Linux engine inside a container, exactly as the leaderboard loads it. It's slower
than the local runner, so use it as the final check before submitting. `--html N`
saves Kaggle's visual replay of the first N matches to `replays/kaggle_env/`.
Needs Docker Desktop running. The image is built on first use from `docker/Dockerfile`.

## Heavy runs on Railway

`railway/Dockerfile` (build context: repo root) builds a run image. At start,
`railway/entrypoint.sh` uses the competition data kept on a private Railway volume
(downloaded once with `KAGGLE_API_TOKEN`, never printed, never in the image), sets up the
engine, runs the command in `RUN_CMD`, uploads logs and replays to a storage bucket and exits.
Setup, starting runs and fetching results: [railway/README.md](railway/README.md).

## Build and submit

```bash
./scripts/build_submission.sh              # -> dist/submission.tar.gz
./scripts/submit.sh "v1: baseline"         # uploads via the Kaggle CLI
```

## A note on what's public

The cabt engine, card data and sample code from Kaggle are licensed for competition
use only, so they stay in `data/` (git-ignored) and are never committed. Only my own
code lives in this repo. Check the competition rules on sharing code during the
competition before pushing anything strategic.

## License

MIT for my own code; see [LICENSE](LICENSE).
