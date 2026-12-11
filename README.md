# PTCG AI Battle

My entry for the Kaggle competition
[The Pokémon Company – PTCG AI Battle Challenge Playground](https://www.kaggle.com/competitions/the-pokemon-company-ptcg-ai-battle-challenge-playground):
an agent that builds a 60-card deck and plays the Pokémon Trading Card Game on the
competition's cabt engine.

## How a submission works

Kaggle expects a `submission.tar.gz` with these files at its root:

| File       | Purpose                                        |
|------------|------------------------------------------------|
| `main.py`  | The agent: gets the game state, returns a move |
| `deck.csv` | The 60-card deck the agent plays               |

Everything under `agent/` is packed into that archive by `scripts/build_submission.sh`.

## Repo layout

```
agent/            # what gets submitted (main.py, deck.csv, helper modules)
scripts/          # download data, build and submit
notebooks/        # exploration and experiments
tests/            # quick checks on the agent and the package
data/             # competition data, git-ignored (licensed, not for redistribution)
```

## Setup

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# Kaggle API token: kaggle.com -> Settings -> API -> Create New Token
mkdir -p ~/.kaggle && mv ~/Downloads/kaggle.json ~/.kaggle/ && chmod 600 ~/.kaggle/kaggle.json

# Accept the competition rules on the Kaggle site first, then:
./scripts/download_data.sh
```

Copy the sample agent and deck from `data/` into `agent/` to get a first valid
submission, then iterate on strategy.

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
