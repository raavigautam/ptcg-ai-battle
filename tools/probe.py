"""Print the shape of the engine's observations and the card data for a deck.

For writing agent rules: which fields an observation has, how each kind of option and
decision context is encoded (one example each), what log events look like, and the card
list's rows for the given deck's cards. Reads replays written by run_matches.py.

  python tools/probe.py replays/<run> --deck decks/metal_toolbox.csv

Needs data/ for card rows (runs on Railway). Prints to the run log only.
"""

import argparse
import csv
import gzip
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def keys(d, depth=0, limit=3) -> object:
    """Nested structure of a value: dict keys with example leaf types."""
    if isinstance(d, dict):
        return {k: keys(v, depth + 1) for k, v in d.items()} if depth < limit else f"dict[{len(d)}]"
    if isinstance(d, list):
        return [keys(d[0], depth + 1)] if d else []
    return type(d).__name__ + (f"={d!r}"[:40] if isinstance(d, (int, str)) else "")


def short(v, n=1500) -> str:
    s = json.dumps(v, ensure_ascii=False, separators=(",", ":"))
    return s if len(s) <= n else s[:n] + f"...(+{len(s) - n})"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("replays", nargs="+")
    ap.add_argument("--deck", help="deck csv whose cards to print from the card list")
    ap.add_argument("--max-files", type=int, default=40)
    args = ap.parse_args()
    files = []
    for r in args.replays:
        files += sorted(Path(r).glob("*.jsonl.gz"))
    files = files[: args.max_files]
    print(f"== probe: {len(files)} replay files")
    by_ctx, by_opt, by_log, main_example = {}, {}, {}, None
    first_obs = None
    for f in files:
        with gzip.open(f, "rt") as fh:
            for line in fh:
                ln = json.loads(line)
                if ln.get("event") != "decision":
                    continue
                obs = ln["obs"]
                first_obs = first_obs or obs
                sel = obs["select"]
                by_ctx.setdefault((sel.get("type"), sel.get("context")), {"select": sel, "choice": ln["choice"]})
                for o in sel["option"]:
                    by_opt.setdefault(o.get("type"), o)
                for lg in obs.get("logs") or []:
                    by_log.setdefault(lg.get("type"), lg)
                if (sel.get("context") == 0 and main_example is None and obs["current"]["turn"] >= 5
                        and any(p["bench"] for p in obs["current"]["players"])):
                    main_example = obs
    if first_obs is None:
        print("no decisions found")
        return
    print("== structure of obs")
    print(json.dumps(keys(first_obs, limit=5), ensure_ascii=False, indent=1)[:6000])
    if main_example:
        print("== a main-phase observation (current), turn", main_example["current"]["turn"])
        print(short(main_example["current"], 6000))
        print("== its select")
        print(short(main_example["select"], 3000))
    print("== one select per (type, context)")
    for (t, c), ex in sorted(by_ctx.items(), key=lambda kv: (str(kv[0][0]), str(kv[0][1]))):
        sel = dict(ex["select"])
        n = len(sel["option"])
        sel["option"] = sel["option"][:5]
        print(f"type={t} context={c} options={n} choice={ex['choice']}: {short(sel, 900)}")
    print("== one option per option type")
    for t, o in sorted(by_opt.items(), key=lambda kv: str(kv[0])):
        print(f"{t}: {short(o, 400)}")
    print("== one log per log type")
    for t, lg in sorted(by_log.items(), key=lambda kv: str(kv[0])):
        print(f"{t}: {short(lg, 400)}")
    if args.deck:
        ids = sorted({int(x) for x in Path(args.deck).read_text().split()})
        path = ROOT / "data" / "EN_Card_Data_R2_full.csv"
        with open(path, encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            print("== card list columns:", reader.fieldnames)
            for row in reader:
                try:
                    cid = int(row["Card ID"])
                except (KeyError, ValueError):
                    continue
                if cid in ids:
                    print(f"card {cid}: " + short({k: v for k, v in row.items() if v not in ("", None)}, 1200))


if __name__ == "__main__":
    main()
