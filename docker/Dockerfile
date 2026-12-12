# Linux image that runs Kaggle's own cabt environment and engine (libcg.so), like the
# leaderboard does. No competition data is baked in: the repo (with data/) is mounted
# at /work when the container runs. Build and run with ./scripts/docker.sh.
FROM python:3.11-slim

# kaggle-environments pulls in JAX, transformers etc. for other games. cabt needs none
# of them, so install it without dependencies plus the few that its core imports.
RUN pip install --no-cache-dir --no-deps kaggle-environments==1.33.3 \
 && pip install --no-cache-dir jsonschema requests numpy termcolor tenacity pyjson5 \
      pydantic pyyaml omegaconf click tqdm pytest

WORKDIR /work
