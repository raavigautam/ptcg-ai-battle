#!/usr/bin/env bash
# Build and submit to Kaggle. Usage: ./scripts/submit.sh "message"
set -euo pipefail
cd "$(dirname "$0")/.."

COMP="the-pokemon-company-ptcg-ai-battle-challenge-playground"
MSG="${1:-$(git rev-parse --short HEAD)}"

./scripts/build_submission.sh
kaggle competitions submit -c "$COMP" -f dist/submission.tar.gz -m "$MSG"
