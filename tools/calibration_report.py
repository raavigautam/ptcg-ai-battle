"""v11 step 0: does the calibrated test rank our submissions the way the leaderboard does?

Reads the matches scripts/calibrate.sh played (logs/runs.jsonl lines since --since: each of our
submitted agents against each field deck in --decks) and the leaderboard scores of those
submissions (Kaggle's `competitions submissions --csv`, matched by the refs in
evals/submissions.md; --scores overrides). Per agent: game and match win rate against each deck,
and the field score = win rates weighted by each deck's field share (meta.json `weight`).
Then the Spearman rank correlation between field scores and leaderboard scores, and the group
check (sub-v7 / sub-v8 above sub-v9 / sub-v9.1). docs/strategy/v11.md section 8, step 0.

  python tools/calibration_report.py --since 20261217-083000 --decks decks/meta \\
      --agents "sub-v1=agents/v2 ..." --submissions logs/submissions.csv
Writes reports/artifacts/calibration.md and .json.
"""

import argparse
import csv
import json
import math
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "reports" / "artifacts"
HIGH, LOW = ("sub-v7", "sub-v8"), ("sub-v9", "sub-v9.1")


def ranks(xs: list[float]) -> list[float]:
    order = sorted(range(len(xs)), key=lambda i: xs[i])
    r = [0.0] * len(xs)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and xs[order[j + 1]] == xs[order[i]]:
            j += 1
        for k in range(i, j + 1):
            r[order[k]] = (i + j) / 2 + 1
        i = j + 1
    return r


def spearman(a: list[float], b: list[float]) -> float | None:
    if len(a) < 3:
        return None
    ra, rb = ranks(a), ranks(b)
    ma, mb = sum(ra) / len(ra), sum(rb) / len(rb)
    cov = sum((x - ma) * (y - mb) for x, y in zip(ra, rb, strict=True))
    va = math.sqrt(sum((x - ma) ** 2 for x in ra))
    vb = math.sqrt(sum((y - mb) ** 2 for y in rb))
    return cov / (va * vb) if va and vb else None


def sub_refs() -> dict[str, str]:
    """sub name -> Kaggle ref, from the table in evals/submissions.md."""
    refs = {}
    for line in (ROOT / "evals" / "submissions.md").read_text().splitlines():
        cells = [c.strip() for c in line.split("|")]
        if len(cells) > 4 and re.fullmatch(r"sub-v[\d.]+", cells[1]) and cells[3].isdigit():
            refs[cells[1]] = cells[3]
    return refs


def leaderboard(path: Path | None, overrides: str) -> dict[str, float]:
    """sub name -> public score."""
    scores: dict[str, float] = {}
    refs = sub_refs()
    if path and path.exists():
        rows = list(csv.DictReader(path.open()))
        for row in rows:
            ref = next((v for k, v in row.items() if k and "ref" in k.lower()), None)
            score = next((v for k, v in row.items() if k and "public" in k.lower()), None)
            for name, r in refs.items():
                if ref and str(ref).strip() == r and score not in (None, "", "None"):
                    scores[name] = float(score)
    for part in filter(None, overrides.split(",")):
        name, _, val = part.partition("=")
        scores[name.strip()] = float(val)
    return scores


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--since", default="")
    ap.add_argument("--decks", type=Path, default=ROOT / "decks" / "meta")
    ap.add_argument("--agents", required=True, help="'label=folder label=folder ...' as scripts/calibrate.sh")
    ap.add_argument("--submissions", type=Path, default=None, help="kaggle competitions submissions --csv output")
    ap.add_argument("--scores", default="", help="'sub-v1=449,sub-v2=418': override or add leaderboard scores")
    args = ap.parse_args()

    meta = json.loads((args.decks / "meta.json").read_text())
    weight = {Path(d["file"]).stem: d["weight"] for d in meta["decks"]}
    label_of = {}
    for pair in args.agents.split():
        label, _, folder = pair.partition("=")
        label_of[folder.rstrip("/")] = label
    cells: dict[str, dict[str, dict]] = {}
    runs = ROOT / "logs" / "runs.jsonl"
    for line in runs.read_text().splitlines() if runs.exists() else []:
        r = json.loads(line)
        if str(r.get("time", "")) < args.since:
            continue
        label = label_of.get(str(r.get("a", "")).rstrip("/"))
        deck = str(r.get("b", "")).rstrip("/").rsplit("/", 1)[-1]
        if label and deck in weight:
            cells.setdefault(label, {})[deck] = r
    scores = leaderboard(args.submissions, args.scores)

    rows = []
    for label, decks in cells.items():
        gw = {d: r["game_w"] / max(r["game_w"] + r["game_l"], 1) for d, r in decks.items()}
        mw = {d: r["match_win_rate"] for d, r in decks.items()}
        covered = sum(weight[d] for d in decks) or 1
        games = sum(r["game_w"] + r["game_l"] for r in decks.values())
        field = sum(weight[d] * gw[d] for d in decks) / covered
        rows.append({"label": label, "field_game": round(field, 4),
                     "field_match": round(sum(weight[d] * mw[d] for d in decks) / covered, 4),
                     "margin95": round(1.96 * math.sqrt(field * (1 - field) / max(games, 1)), 4),
                     "games": games, "decks": len(decks), "per_deck": {d: round(v, 3) for d, v in gw.items()},
                     "errors": sum(r.get("errors_a", 0) for r in decks.values()),
                     "fallbacks": sum(r.get("fallbacks_a", 0) for r in decks.values()),
                     "score": scores.get(label)})
    rows.sort(key=lambda r: -r["field_game"])
    paired = [r for r in rows if r["score"] is not None]
    rho = spearman([r["field_game"] for r in paired], [r["score"] for r in paired])
    by = {r["label"]: r["field_game"] for r in rows}
    group = None
    if all(x in by for x in HIGH + LOW):
        group = min(by[x] for x in HIGH) > max(by[x] for x in LOW)
    passed = rho is not None and rho >= 0.8 and bool(group)

    decks = sorted(weight, key=lambda d: -weight[d])
    lines = ["# v11 step 0: calibration of the field test", "",
             (f"Field: {len(decks)} decks from {meta.get('days')}, weighted by field share. "
              f"Agents: {len(rows)}. Leaderboard scores for {len(paired)}."), "",
             "| Agent | Leaderboard | Field (games) | ± | Field (matches) | Games | Errors | "
             + " | ".join(f"{d} ({weight[d]:.2f})" for d in decks) + " |",
             "|---|---|---|---|---|---|---|" + "---|" * len(decks)]
    for r in rows:
        lines.append(f"| {r['label']} | {r['score'] if r['score'] is not None else '-'} | {r['field_game']:.3f} | "
                     f"{r['margin95']:.3f} | {r['field_match']:.3f} | {r['games']} | {r['errors']} | "
                     + " | ".join(str(r["per_deck"].get(d, "-")) for d in decks) + " |")
    lines += ["", (f"Spearman (field games vs leaderboard), {len(paired)} agents: {rho:.2f}"
                   if rho is not None else "Spearman: n/a (fewer than 3 scored agents)"),
              f"Group check ({'/'.join(HIGH)} above {'/'.join(LOW)}): {group}",
              f"**Calibration {'PASSED' if passed else 'NOT passed'}** (needs Spearman >= 0.8 and the group check)."]
    text = "\n".join(lines) + "\n"
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "calibration.md").write_text(text)
    (OUT / "calibration.json").write_text(json.dumps({"rows": rows, "spearman": rho, "group": group,
                                                       "passed": passed, "weights": weight}, indent=1))
    print(text, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
