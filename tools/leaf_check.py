"""Gate a submit on the value model actually scoring search leaves inside Kaggle's environment.

  SEARCH_SMOKE_LOG=logs/kenv.jsonl python tools/kaggle_env_match.py first -n 4 ...
  python tools/leaf_check.py logs/kenv.jsonl      # exit 1 on 0 model leaves or any leaf error

A missing numpy or card table makes the agent fall back to v7's heuristic without an error,
which only this check catches.
"""
import json
import sys
from collections import Counter


def check(path: str) -> int:
    searches, leaves, errors = 0, 0, Counter()
    with open(path) as f:
        for line in f:
            try:
                r = json.loads(line)
            except json.JSONDecodeError:
                continue
            leaf = r.get("leaf")
            if leaf is None:
                continue
            searches += 1
            leaves += leaf.get("n", 0)
            errors.update(leaf.get("errors") or {})
    print(f"Kaggle-env value model check: {searches} searches, {leaves} model leaves, "
          f"{sum(errors.values())} leaf errors {dict(errors.most_common(3))}")
    return 0 if leaves > 0 and not errors else 1


if __name__ == "__main__":
    sys.exit(check(sys.argv[1] if len(sys.argv) > 1 else "logs/kenv.jsonl"))
