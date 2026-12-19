#!/usr/bin/env bash
# Pack the submission into dist/submission.tar.gz:
#   main.py, deck.csv and helper modules from agent/  (our code, in git; SRC=agents/vN packs a
#                                                      frozen folder instead)
#   cg/ engine package from the official sample       (licensed, never in git)
set -euo pipefail
cd "$(dirname "$0")/.."

SAMPLE="data/sample_submission/sample_submission/sample_submission"

SRC="${SRC:-agent}"
SRC="${SRC%/}"
for f in "$SRC/main.py" "$SRC/deck.csv"; do
  [[ -f "$f" ]] || { echo "Missing $f"; exit 1; }
done
[[ -d "$SAMPLE/cg" ]] || { echo "Missing $SAMPLE/cg. Run ./scripts/download_data.sh first."; exit 1; }

# v8: the value model's features read the numbers-only card table (git-ignored, built from the
# card data here). Weights without the table would score leaves on wrong features.
if [[ -f "$SRC/value_weights.npz" ]]; then
  python tools/build_card_table.py
  [[ -s agent/card_table.json ]] || { echo "agent/card_table.json missing: the value model can't run"; exit 1; }
fi

# v9 (docs/strategy/v9.md): the policy prior must ship. ALLOW_NO_POLICY=1 builds without it, for
# runs of the code before a policy is trained (the agent then plays as v8); never for a submission.
if [[ ! -f "$SRC/policy_weights.npz" && "${ALLOW_NO_POLICY:-}" != "1" ]]; then
  echo "agent/policy_weights.npz missing: train it (tools/train_deck_policy.py) or set ALLOW_NO_POLICY=1 for a test build"
  exit 1
fi
if [[ -f "$SRC/policy_weights.npz" ]]; then
  python tools/build_card_table.py
  [[ -s agent/card_table.json ]] || { echo "agent/card_table.json missing: the policy can't run"; exit 1; }
fi

# v11 (docs/strategy/v11.md 14): the move models, deck belief and our deck's policy must ship and load,
# and our policy must be our deck's model. ALLOW_NO_MOVE_MODELS=1 builds without move models or the
# belief (test builds only; the agent then plays the opponent generic in rollouts).
if [[ -f "$SRC/move_policy.py" ]]; then
  if [[ "$SRC" != "agent" && -s agent/card_table.json ]]; then cp agent/card_table.json "$SRC/"; fi
  if [[ "${ALLOW_NO_MOVE_MODELS:-}" == "1" ]]; then
    python tools/v11_bundle.py check --folder "$SRC" --allow-missing
  else
    python tools/v11_bundle.py check --folder "$SRC"
  fi
fi

STAGE="$(mktemp -d)"
trap 'rm -rf "$STAGE"' EXIT

rsync -a --exclude='battery-policy.txt' --exclude='__pycache__' --exclude='*.pyc' "$SRC/" "$STAGE/"
# v11.2 (docs/strategy/v11.2.md): an agent on the v11 encoder ships none of the pre-v11 modules or weights
if [[ -f "$SRC/v11_features.py" ]]; then
  rm -f "$STAGE"/{search_core,policy_features,policy_model,value_features,value_model}.py \
        "$STAGE"/value_weights.npz "$STAGE"/deck_prior.json
fi
# the card table is built into agent/ (git-ignored); a frozen folder gets the same file
if [[ "$SRC" != "agent" && -s agent/card_table.json ]]; then cp agent/card_table.json "$STAGE/"; fi
echo "Packing $SRC"
mkdir -p "$STAGE/cg"
# Kaggle runs Linux: ship the .py wrappers and the Linux libraries only.
cp "$SAMPLE"/cg/*.py "$STAGE/cg/"
cp "$SAMPLE/cg/libcg.so" "$SAMPLE/cg/libcg-arm64.so" "$STAGE/cg/"

DECK_LINES=$(grep -c . "$STAGE/deck.csv")
[[ "$DECK_LINES" -eq 60 ]] || { echo "deck.csv has $DECK_LINES cards, expected 60"; exit 1; }

mkdir -p dist
tar -czf dist/submission.tar.gz -C "$STAGE" .
echo "Built dist/submission.tar.gz ($(du -h dist/submission.tar.gz | cut -f1)):"
tar -tzf dist/submission.tar.gz | sort
