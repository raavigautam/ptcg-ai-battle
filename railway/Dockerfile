# Run image for heavy eval runs (SPRT, ladder) on Railway. Build context is the repo root:
#   docker build -f railway/Dockerfile -t ptcg-runs .
# No competition data is baked in: railway/entrypoint.sh downloads it at start, using
# KAGGLE_USERNAME and KAGGLE_KEY from the environment, then runs $RUN_CMD and exits.
FROM python:3.11-slim

# unzip: download_data.sh unpacks the competition archive with it.
RUN apt-get update && apt-get install -y --no-install-recommends unzip \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Unbuffered, so progress lines reach the Railway log as they happen.
ENV PYTHONUNBUFFERED=1
ENTRYPOINT ["bash", "railway/entrypoint.sh"]
