#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
: "${RUN_ID:?Railway job required}"
: "${RAILWAY_GIT_COMMIT_SHA:?missing revision}"
[[ "${APPROVED_RELEASE:-}" == "$RAILWAY_GIT_COMMIT_SHA" ]] || exit 2
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 SEARCH_BUDGET_SCALE=1 AGENT_OFF=''
comp=the-pokemon-company-ptcg-ai-battle-challenge-playground
msg="sub-v11.4 Battery fresh confirmation ${RAILWAY_GIT_COMMIT_SHA:0:8}"
test ! -e data/.submitted-battery-release1
kaggle competitions submissions -c "$comp" > /tmp/prior
head -7 /tmp/prior
if grep -Fq 'sub-v11.4' /tmp/prior; then echo 'Already submitted'; exit 1; fi
kaggle competitions list -s ptcg | head -6 || true
export SRC=dist/battery-playbook
mkdir -p dist
python tools/battery_release.py
./scripts/build_submission.sh
tar -xOf dist/submission.tar.gz ./deck.csv | cmp - decks/battery_v11_4.csv
tar -xOf dist/submission.tar.gz ./battery_plan.py | cmp - agents/battery/battery_plan.py
tar -xOf dist/submission.tar.gz ./main.py | cmp - "$SRC/main.py"
for module in turn_search.py release_search.py; do
    tar -xOf dist/submission.tar.gz "./$module" | cmp - "$SRC/$module"
done
sha256sum dist/submission.tar.gz > logs/battery-release.sha256
export SEARCH_SMOKE_LOG=logs/kenv.jsonl
pids=()
for group in 1 2 3; do
    python tools/kaggle_env_match.py first -n 2 --fail-on-error --replays all &
    pids+=("$!")
    sleep 3
done
python tools/kaggle_env_match.py random -n 3 --fail-on-error --replays all &
pids+=("$!")
rc=0
for pid in "${pids[@]}"; do wait "$pid" || rc=1; done
test "$rc" = 0
python tools/v11_bundle.py kenv "$SEARCH_SMOKE_LOG" --max-game-s 300
python - <<'PYTHON'
import json
from collections import Counter
from pathlib import Path
runs = [json.loads(line) for line in Path("logs/runs.jsonl").read_text().splitlines()]
assert sorted((r["b"],r["matches"]) for r in runs) == [("first",2)]*3+[("random",3)]
assert all(r["game_s_max"] and not r["errors_a"] and not r["errors_b"] for r in runs)
stats = Counter()
for line in Path("logs/kenv.jsonl").read_text().splitlines():
    row = json.loads(line)
    if row.get("kind") != "turn_search":
        continue
    stats[row.get("confirmation","skip")] += 1
    stats["confirmed"] += int(row.get("confirmed",False))
    stats["pairs"] += row.get("fresh_pairs",0)
    stats["policy_errors"] += row.get("policy_errors",0)
print("Battery search",dict(stats))
assert stats["policy_errors"] == 0 and stats["no challenger"] + stats["fresh"] > 0
PYTHON
sha256sum -c logs/battery-release.sha256
kaggle competitions submissions -c "$comp" > /tmp/latest
if grep -Fq 'sub-v11.4' /tmp/latest; then echo 'Already submitted'; exit 1; fi
mkdir data/.submitted-battery-release1
kaggle competitions submit -c "$comp" -f dist/submission.tar.gz -m "$msg"
kaggle competitions submissions -c "$comp" > logs/battery-submission.txt
head -6 logs/battery-submission.txt
