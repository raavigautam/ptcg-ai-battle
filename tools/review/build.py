"""Build a private, self-contained review desk from Railway replay reports."""

import argparse
import base64
import gzip
import json
from pathlib import Path


def compress(obj):
    data = json.dumps(obj, separators=(",", ":")).encode()
    return base64.b64encode(gzip.compress(data, compresslevel=4, mtime=0)).decode()


def compact(steps):
    pool, index = [], {}

    def ref(obj):
        key = json.dumps(obj, ensure_ascii=False)
        if key not in index:
            index[key] = len(pool)
            pool.append(obj)
        return index[key]

    rows = [[s["t"], s["p"], s["ctx"], list(map(ref, s["opts"])), s["ch"],
             list(map(ref, s["b"])), s.get("tags", [])] for s in steps]
    return [pool, rows]


def read_reports(root):
    for file in sorted((root / "reports").glob("*_kaggle-ladder-*/games.json")):
        report = json.loads(file.read_text())
        sub = str(report["summary"]["submission"])
        records = root / "logs" / "kaggle_episodes" / sub / "episodes.jsonl"
        public = {str(r["episode"]) for r in map(json.loads, records.read_text().splitlines())
                  if str(r["type"]).upper().endswith("PUBLIC")}
        for g in report["games"]:
            if g["stem"].split("_")[0][2:] not in public:
                continue
            seat = g["a_seat"]
            meta = [sub, g["stem"], g["result"], g["end"], g["turns"], seat,
                    g["first"], g["prizes"], list(g["tags"]), g["agents"][1 - seat]]
            html = (file.parent / "games" / (g["stem"] + ".html")).read_text()
            data = json.loads(html.split('id="data">', 1)[1].split("</script>", 1)[0])
            yield meta, compact(data["steps"])


def build(games, out):
    rows = []
    for meta, (pool, steps) in games:
        if not steps:
            raise ValueError(meta[1])
        for step in steps:
            for seat, ref in enumerate(step[5]):
                if seat != meta[5]:
                    pool[ref].pop("handCards", None)
        rows.append([*meta, compress([pool, steps])])
    if not rows:
        raise ValueError("No public games found")
    template = Path(__file__).with_name("desk.html").read_text()
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(template.replace("__GAMES__", json.dumps(rows).replace("<", r"\u003c")))
    print(f"{len(rows)} games in {out}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, help="Run folder with logs/ and reports/")
    parser.add_argument("--out", type=Path, default=Path("reports/review.html"))
    args = parser.parse_args()
    build(read_reports(args.root), args.out)
