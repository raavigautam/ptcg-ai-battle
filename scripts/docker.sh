#!/usr/bin/env bash
# Run a command in the Linux container with Kaggle's real cabt environment.
# Usage: ./scripts/docker.sh python tools/kaggle_env_match.py first -n 20
set -euo pipefail
cd "$(dirname "$0")/.."
IMAGE=ptcg-kaggle-env
docker image inspect "$IMAGE" >/dev/null 2>&1 || docker build -q -t "$IMAGE" docker/ >/dev/null
docker run --rm -v "$PWD":/work -w /work "$IMAGE" "$@"
