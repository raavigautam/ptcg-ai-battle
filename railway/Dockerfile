# Run image for heavy eval runs (SPRT, ladder) on Railway. Build context is the repo root:
#   docker build -f railway/Dockerfile -t ptcg-runs .
# No competition data is baked in: railway/entrypoint.sh downloads it at start, using
# KAGGLE_USERNAME and KAGGLE_KEY from the environment, then runs $RUN_CMD and exits.
FROM python:3.11-slim

# unzip: download_data.sh unpacks the competition archive with it.
# rsync: build_submission.sh stages the submission with it.
# gcc, libc6-dev: build_engine.sh compiles the engine seed shim (tools/engine_seed/rd_shim.c)
# for seeded local evals (run_matches.py --engine-seed).
RUN apt-get update && apt-get install -y --no-install-recommends unzip rsync gcc libc6-dev \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Kaggle's own cabt environment, for eval stage 3 (tools/kaggle_env_match.py). Same pins
# as docker/Dockerfile: it pulls in JAX etc. for other games, so install it without
# dependencies plus the few its core imports. It bundles its own engine build.
RUN pip install --no-cache-dir --no-deps kaggle-environments==1.33.3 \
 && pip install --no-cache-dir jsonschema requests termcolor tenacity pyjson5 \
      pydantic pyyaml omegaconf click tqdm

COPY . .

# Unbuffered, so progress lines reach the Railway log as they happen.
ENV PYTHONUNBUFFERED=1
ENTRYPOINT ["bash", "railway/entrypoint.sh"]
