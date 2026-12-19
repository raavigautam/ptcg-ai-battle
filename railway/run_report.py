"""Summarize one Railway command using only structured outputs."""

import json
import os
import sys
from collections import Counter
from pathlib import Path


def match(row):
    if row.get("env") == "kaggle-ladder":
        return (
            f"- Submission {row['submission']} · {row['ladder']} ladder episodes, "
            f"{row['won']} wins, {row['lost']} losses. Unfinished across all episodes {row['not_done']}."
        )
    if row.get("env") == "kaggle":
        return (
            f"- Kaggle environment vs {row['b']} · W/L/D {row['match_w']}/{row['match_l']}/{row['match_d']}. "
            f"Errors A/B {row['errors_a']}/{row['errors_b']}. Slowest move {row['move_ms_max']} ms."
        )
    w, l, d = (row["match_" + k] for k in "wld")
    n = w + l + d
    score = (w + d / 2) / n if n else None
    paired = row.get("paired")
    interval = (
        f"Paired score {paired['rate']:.1%} ± {paired['margin95']:.1%} (95%, {paired['pairs']} pairs)"
        if paired and paired["pairs"] > 1
        else "Paired interval unavailable"
    )
    result = f"{score:.1%}" if n else "unavailable"
    return (
        f"- {row['a']} vs {row['b']} · W/L/D {w}/{l}/{d} of {row['matches']} scheduled · "
        f"score {result} (half credit for draws). {interval}. "
        f"Errors A/B {row['errors_a']}/{row['errors_b']}, fallbacks {row['fallbacks_a']}/{row['fallbacks_b']}, "
        f"A mean/max {row['avg_ms_a']}/{row['max_ms_a']} ms."
    )


def battery(data):
    days = data["days"]
    if not days:
        raise ValueError
    lines = [
        (
            f"{min(d[0] for d in days)} through {max(d[0] for d in days)}, {len(days)} dates, "
            f"{sum(d[2] for d in days)} completed matches, {sum(data['errors'].values())} exclusions."
        )
    ]
    for k, label in [
        ("exact", "Exact 60"),
        ("near", "54+ shared"),
        ("MEG", "All three"),
        ("ME", "Metagross + Excadrill"),
        ("G", "Mega Gardevoir"),
    ]:
        s = data["stats"].get(k, {})
        lines.append(
            f"- {label} · {s.get('w', 0)} wins in {s.get('n', 0)} deck appearances, {s.get('dec', 0)} decisions."
        )
    lines.append(
        "Groups overlap. Missing examples cannot establish performance. See logs/battery-audit.json."
    )
    return lines


def playbook_summary(data):
    delta = data["paired_delta"]
    low, high = delta["bootstrap95"]
    lines = [
        (
            f"Playbook minus original BO3 score {delta['mean']:+.1%} "
            f"(paired bootstrap 95% interval {low:+.1%} to {high:+.1%})."
        )
    ]
    for arm, counts in data.items():
        if "blank_stages" in counts:
            stages = counts["blank_stages"]
            lines.append(
                f"- {arm} zero-Prize losses · no attack offered {stages.get('never_offered', 0)}, "
                f"offered but never chosen {stages.get('offered_never_selected', 0)}, "
                f"attack chosen {stages.get('attack_selected', 0)}."
            )
    lines.append(
        "Review logs/zero-prize.json and logs/playbook-check.json before promotion."
    )
    return lines


def calibration_summary(data):
    c = data["comparison"]
    interval = c["delta95"]
    uncertainty = (
        "insufficient blocks"
        if interval is None
        else f"{interval[0]:+.3f} to {interval[1]:+.3f}"
    )
    lines = ["V11.5 reply calibration against " + data["evaluation"]["opponent"]]
    for name in ("development", "evaluation"):
        x = data[name]
        n = x["counts"]
        lines.append(
            f"- {name} {x['run']} · {n['scored']}/{n['turns']} turns scored, "
            f"{n['turns'] - n['scored']} excluded, {n.get('world_cap', 0)} capped worlds excluded."
        )
    lines.append(
        f"Reply Prize MAE · mixture {c['mixture']['mae']:.3f}, "
        f"worst-for-us {c['held_out']['worst']['mae']:.3f}. "
        f"Mixture signed bias {c['mixture']['bias']:+.3f}. "
        f"Paired difference 95% interval {uncertainty} over {c['blocks']} blocks."
    )
    lines.append(
        "Diagnostic only. Review coverage in logs/reply-calibration.json and replay steps in logs/evaluation-attacks.json."
    )
    return lines


def build(root, status, seconds):
    logs = root / "logs"
    meta = {
        "version": 1,
        "run": os.getenv("RUN_ID", "local"),
        "revision": os.getenv("RAILWAY_GIT_COMMIT_SHA", "unknown"),
        "exit_code": status,
        "seconds": seconds,
        "matches": [],
        "replays": [],
        "warnings": [],
    }
    lines = []

    def read(path, fn):
        try:
            return fn(json.loads(path.read_text()))
        except (ValueError, TypeError, KeyError, IndexError, OSError, AttributeError):
            meta["warnings"].append(str(path.relative_to(root)))
            return None

    runs = logs / "runs.jsonl"
    if runs.exists():
        for line in runs.read_text(errors="replace").splitlines():
            try:
                row = json.loads(line)
                lines.append(match(row))
                meta["matches"].append(row)
            except (ValueError, TypeError, KeyError, AttributeError):
                meta["warnings"].append("logs/runs.jsonl")
    calibration = logs / "reply-calibration.json"
    if calibration.exists():
        lines.extend(read(calibration, calibration_summary) or [])
    pilot = logs / "battery-pilot.json"
    if pilot.exists():
        for arm in read(pilot, lambda x: x) or []:
            s = arm["stats"]
            lines.append(
                f"- {arm['arm']} · {s['games']} games, Metagross by own T2 {s.get('early', 0)}, "
                f"attacked {s.get('attacked', 0)}, loaded Excadrill {s.get('loaded', 0)}, "
                f"Gardevoir {s.get('gardevoir', 0)}, zero Prizes in {s.get('blank', 0)}/{s.get('losses', 0)} losses."
            )
        lines.append(
            "Pilot only. Search disabled or reduced. See logs/battery-pilot.json."
        )
    challenge = logs / "playbook-check.json"
    if challenge.exists():
        lines.extend(read(challenge, playbook_summary) or [])
    audit = logs / "battery-audit.json"
    if audit.exists():
        lines.extend(read(audit, battery) or [])
    for folder in sorted((root / "replays").glob("*/")):
        path = root / "reports" / folder.name / "games.json"
        games = read(path, lambda obj: obj["games"])
        if games is None:
            continue
        losses = [g for g in games if g["result"] == "lost"]
        counts = Counter(t for g in losses for t in g["tags"])
        index = f"reports/{folder.name}/index.html"
        meta["replays"].append(
            {
                "index": index,
                "saved": len(games),
                "losses": len(losses),
                "flags": dict(counts),
            }
        )
        if len(games) != sum(1 for _ in folder.glob("*.jsonl.gz")):
            meta["warnings"].append(index)
        flags = (
            ", ".join(f"{t} ({n})" for t, n in counts.most_common(3)) or "none recorded"
        )
        lines.append(
            f"- {index} · {len(losses)} saved losses. Games per flag (review leads only) — {flags}."
        )
    state = "INCOMPLETE" if status or meta["warnings"] else "Command succeeded"
    header = (
        f"# {meta['run']} · {state} · exit {status}\n\nRevision {meta['revision']} · {seconds}s before upload. "
        f"{len(meta['warnings'])} reporting warnings. Full records in logs/metrics.json.\n"
    )
    if not lines:
        lines.append(
            "No supported metrics found. Inspect job artifacts before drawing conclusions."
        )
    for i, line in enumerate(lines):
        if len((header + line).split()) > 475 or len(header + line) > 3900:
            header += (
                f"\n{len(lines) - i} more entries omitted. See detailed artifacts.\n"
            )
            break
        header += line + "\n"
    (logs / "metrics.json").write_text(json.dumps(meta))
    (logs / "summary.md").write_text(header)


if __name__ == "__main__":
    build(Path("."), int(sys.argv[1]), int(sys.argv[2]))
