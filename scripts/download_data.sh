#!/usr/bin/env bash
# Download competition files into data/ (git-ignored).
# Requires ~/.kaggle/kaggle.json and having accepted the rules on Kaggle.
set -euo pipefail

COMP="the-pokemon-company-ptcg-ai-battle-challenge-playground"
cd "$(dirname "$0")/.."

mkdir -p data
kaggle competitions download -c "$COMP" -p data
unzip -o -q "data/${COMP}.zip" -d data
rm -f "data/${COMP}.zip"
echo "Downloaded to data/:"
ls data
