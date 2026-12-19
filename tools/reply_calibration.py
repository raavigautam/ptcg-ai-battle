"""Offline V11.5 diagnostics for Railway. Input is run_matches --replays all."""

import argparse
import gzip
import json
import math
import random
import re
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean

LABELS = ("greedy", "goal", "sampled", "worst")
ATTACKS = {
    (747, 1078): "Overflowing Wishes",
    (747, 1079): "Mega Symphonia",
    (1406, 1747): "Undermine",
    (1406, 1748): "Maximum Drilling",
}


def attack(row, seat):
    obs = row["obs"]
    active = (obs["current"]["players"][seat].get("active") or [None])[0] or {}
    for i in row["choice"]:
        opt = obs["select"]["option"][i]
        if opt["type"] == 13:
            key = active.get("id"), opt.get("attackId")
            return ATTACKS.get(key, f"card {key[0]} attack {key[1]}")
    return None


def extract(lines, game, match, counts, attacks):
    """One first-MAIN forecast per own turn. Attack pointers are independent of forecast availability."""
    if (
        not lines
        or lines[-1]["event"] != "result"
        or lines[-1].get("winner") not in (0, 1, 2)
    ):
        counts["invalid_game"] += 1
        return
    seat = lines[-1]["a_seat"]
    states = {}
    turns = defaultdict(list)
    final = None
    step = -1
    for row in lines:
        if row["event"] not in ("decision", "final"):
            continue
        step += 1
        obs = row["obs"]
        cur = obs["current"]
        t = cur["turn"]
        if row["event"] == "final":
            final = cur
            continue
        states.setdefault(t, cur)
        if row["player"] == seat and obs["select"]["context"] == 0:
            turns[t].append((step, row))
    if final is None:
        counts["missing_final"] += 1
        return
    counts["games"] += 1
    for t, prompts in turns.items():
        counts["turns"] += 1
        index, first = prompts[0]
        boundary = states.get(t + 1)
        end = states.get(t + 2)
        if end is None and final["turn"] in (t + 1, t + 2):
            end = final
        own_end = boundary or (final if final["turn"] == t else None)
        offered = next(
            (
                ptr
                for ptr, pr in prompts
                if any(o["type"] == 13 for o in pr["obs"]["select"]["option"])
            ),
            None,
        )
        for pointer, prompt in prompts:
            name = attack(prompt, seat)
            if name:
                before = prompt["obs"]["current"]["players"][seat].get("prize")
                after = own_end["players"][seat].get("prize") if own_end else None
                gain = (
                    len(before) - len(after)
                    if before is not None and after is not None
                    else None
                )
                players = prompt["obs"]["current"]["players"]
                target = (players[1 - seat].get("active") or [None])[0] or {}
                source = (players[seat].get("active") or [None])[0] or {}
                attacks.append(
                    {
                        "game": game,
                        "turn": t,
                        "step": pointer,
                        "attack": name,
                        "first_offer": offered,
                        "attacker_id": source.get("id"),
                        "target_active_id": target.get("id"),
                        "target_active_hp": target.get("hp"),
                        "energy": source.get("energies"),
                        "reason": prompt.get("reason"),
                        "lost_without_prizes": lines[-1]["winner"] == 1 - seat
                        and len(final["players"][seat].get("prize") or []) == 6,
                        "prizes_after_choice": gain,
                        "lost": lines[-1]["winner"] == 1 - seat,
                    }
                )
        if boundary is None or end is None:
            counts["terminal_own" if final["turn"] == t else "missing_boundary"] += 1
            continue
        start_p = boundary["players"][1 - seat].get("prize")
        end_p = end["players"][1 - seat].get("prize")
        if start_p is None or end_p is None or not 0 <= len(end_p) <= len(start_p) <= 6:
            counts["invalid_prizes"] += 1
            continue
        audit = (first.get("search") or {}).get("reply_audit")
        if not audit:
            counts["missing_forecast"] += 1
            continue
        if audit.get("action") != first["choice"]:
            counts["action_mismatch"] += 1
            continue
        for why, n in audit["excluded"].items():
            counts["world_" + why] += n
        values = audit["values"]
        if (
            not audit["used"]
            or len(values) != 4
            or not all(math.isfinite(x) and 0 <= x <= 6 for x in values)
        ):
            counts["no_valid_world"] += 1
            continue
        counts["world_used"] += audit["used"]
        counts["scored"] += 1
        yield {
            "game": game,
            "match": match,
            "step": index,
            "turn": t,
            "seat": seat,
            "phase": "opening" if t <= 6 else "middle" if t <= 12 else "late",
            "terminal": end is final,
            "actual": len(start_p) - len(end_p),
            **dict(zip(LABELS, values, strict=True)),
        }


def forecast(row, weights):
    return sum(w * row[k] for w, k in zip(weights, LABELS[:3], strict=True))


def metrics(rows, weights):
    errors = defaultdict(list)
    for r in rows:
        value = r[weights] if isinstance(weights, str) else forecast(r, weights)
        errors[r["match"]].append(value - r["actual"])
    if not errors:
        raise ValueError("No matched forecasts")
    return {
        "mae": mean(mean(map(abs, v)) for v in errors.values()),
        "bias": mean(mean(v) for v in errors.values()),
        "turns": len(rows),
        "matches": len(errors),
    }


def fit(rows):
    grid = [
        (g / 20, h / 20, (20 - g - h) / 20) for g in range(21) for h in range(21 - g)
    ]

    def score(w):
        m = metrics(rows, w)
        return round(m["mae"], 12), round(abs(m["bias"]), 12), -w[0], -w[1]

    return min(grid, key=score)


def compare(dev, test):
    if {r["match"] // 2 for r in dev} & {r["match"] // 2 for r in test}:
        raise ValueError("Shared seat-swapped block")
    weights = fit(dev)
    result = {
        "weights": dict(zip(LABELS[:3], weights, strict=True)),
        "held_out": {k: metrics(test, k) for k in LABELS},
        "mixture": metrics(test, weights),
    }
    groups = defaultdict(list)
    for r in test:
        groups[r["match"]].append(r)
    blocks = defaultdict(list)
    for match, rows in groups.items():
        blocks[match // 2].append(
            metrics(rows, weights)["mae"] - metrics(rows, "worst")["mae"]
        )
    result["blocks"] = len(blocks)
    result["delta95"] = None
    if len(blocks) >= 2:
        rng = random.Random(11501)
        samples = sorted(
            mean(
                x
                for block in rng.choices(list(blocks.values()), k=len(blocks))
                for x in block
            )
            for _ in range(2000)
        )
        result["delta95"] = [samples[49], samples[1949]]
    for field in ("seat", "phase", "terminal"):
        result[field] = {}
        for v in {row[field] for row in test}:
            subset = [row for row in test if row[field] == v]
            result[field][str(v)] = {
                "mixture": metrics(subset, weights),
                "worst": metrics(subset, "worst"),
            }
    return result


def collect(folder):
    counts = Counter()
    attacks, rows = [], []
    matches = set()
    for path in sorted(folder.glob("*.jsonl.gz")):
        game = path.name.split(".")[0]
        found = re.fullmatch(r"m(\d+)_g(\d+)_aseat([01])", game)
        if not found:
            raise ValueError(f"Expected run_matches replay, got {game}")
        match = int(found[1])
        matches.add(match)
        with gzip.open(path, "rt") as stream:
            lines = [json.loads(line) for line in stream]
        if (
            not lines
            or lines[-1].get("a_seat") != int(found[3])
            or match % 2 != int(found[3])
        ):
            raise ValueError(f"Missing or mismatched seat for {game}")
        rows.extend(extract(lines, game, match, counts, attacks))
    if not matches or any(m ^ 1 not in matches for m in matches):
        raise ValueError("Need complete seat-swapped match blocks")
    counts["matches"] = len(matches)
    return counts, rows, attacks


def report(dev_run, test_run, out):
    if (
        dev_run["engine_seed"] == test_run["engine_seed"]
        or Path(dev_run["replays"]).resolve() == Path(test_run["replays"]).resolve()
        or dev_run["run"] == test_run["run"]
        or dev_run["time"] >= test_run["time"]
    ):
        raise ValueError("Need a later independent evaluation seed")
    if any(dev_run[k] != test_run[k] for k in ("a", "b", "bo")):
        raise ValueError("Inconsistent agents or match format")
    summary = {}
    groups = []
    for label, run in (("development", dev_run), ("evaluation", test_run)):
        if any(run[k] for k in ("errors_a", "errors_b", "fallbacks_a", "fallbacks_b")):
            raise ValueError("Unclean run")
        counts, rows, attacks = collect(Path(run["replays"]))
        if counts["matches"] != run["matches"] or counts["games"] != sum(
            run["game_" + k] for k in "wld"
        ):
            raise ValueError("Incomplete replay set")
        out.mkdir(parents=True, exist_ok=True)
        (out / f"{label}-turns.json").write_text(json.dumps(rows))
        (out / f"{label}-attacks.json").write_text(json.dumps(attacks))
        conversion = defaultdict(Counter)
        for a in attacks:
            n = a["prizes_after_choice"]
            conversion[a["attack"]][
                "unknown" if n is None else "gain" if n > 0 else "no_gain"
            ] += 1
        summary[label] = {
            "counts": counts,
            "opponent": run["b"],
            "conversion": conversion,
            "run": run["run"],
            "seed": run["engine_seed"],
        }
        # Reconstruct global block IDs from seeded_engine.game_seed (before the game offset).
        for row in rows:
            row["match"] = 2 * (run["engine_seed"] * 1_000_003) + row["match"]
        groups.append(rows)
    # Retain exclusions even if neither run has usable matched forecasts.
    if not all(groups):
        (out / "reply-coverage.json").write_text(json.dumps(summary, indent=2))
        raise ValueError("Missing forecast coverage. See logs/reply-coverage.json")
    result = compare(*groups)
    summary["comparison"] = result
    (out / "reply-calibration.json").write_text(json.dumps(summary, indent=2))
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "runs", type=Path, help="runs.jsonl with exactly two successive observer runs"
    )
    parser.add_argument("--out", type=Path, default=Path("logs"))
    args = parser.parse_args()
    dev, test = [
        json.loads(line) for line in args.runs.read_text().splitlines() if line.strip()
    ]
    summary = report(dev, test, args.out)
    print("REPLY", json.dumps(summary["comparison"]))


if __name__ == "__main__":
    main()
