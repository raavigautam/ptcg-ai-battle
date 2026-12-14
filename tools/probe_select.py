"""Print the raw selections of one decision context from replays, with what was chosen.

  python tools/probe_select.py replays/<run> --context 22 21 --limit 8

Used to check what the engine shows at a decision before writing a rule for it (for
example: does X-Boot's "attach to" step say which energy card is being placed?). Prints
card ids and option fields only, so it needs no competition data.
"""

import argparse
import gzip
import json
from pathlib import Path


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder")
    ap.add_argument("--context", type=int, nargs="+", required=True)
    ap.add_argument("--limit", type=int, default=8, help="sequences to print")
    args = ap.parse_args()
    shown = 0
    for path in sorted(Path(args.folder).glob("*.jsonl.gz")):
        with gzip.open(path, "rt") as fh:
            lines = [json.loads(x) for x in fh]
        prev = None
        for i, ln in enumerate(lines):
            if ln.get("event") != "decision":
                continue
            sel = ln["obs"]["select"]
            ctx = sel.get("context")
            if ctx not in args.context:
                prev = ctx
                continue
            if prev not in args.context:
                shown += 1
                if shown > args.limit:
                    return
                print(f"\n=== {path.name} line {i} turn {ln['obs']['current'].get('turn')} player {ln['player']}")
            prev = ctx
            print(json.dumps({"context": ctx, "choice": ln.get("choice"),
                              "select": {k: v for k, v in sel.items()}}, separators=(",", ":"))[:3000])


if __name__ == "__main__":
    main()
