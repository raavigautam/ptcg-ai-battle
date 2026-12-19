import gzip
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from check_battery_release import check


@pytest.mark.parametrize("failure", ["none", "deck", "missing", "runtime", "tally"])
def test_gate_without_game_d(tmp_path, failure):
    csv = ROOT / "decks/battery_v11_4.csv"
    deck = list(map(int, csv.read_text().split()))
    runs = []
    for n in range(4):
        folder = tmp_path / str(n)
        folder.mkdir()
        count = 3 if n == 3 else 2
        runs.append(
            {
                "b": "random" if n == 3 else "first",
                "matches": count,
                "replays": str(folder),
                "game_s_max": 200,
                "errors_a": 0,
                "errors_b": 0,
                "game_w": 2 * count,
                "game_l": 0,
                "match_w": count,
                "match_l": 0,
                "match_d": 0,
            }
        )
        for m in range(count):
            seat = m % 2
            for g in range(3 if m == 1 else 2):
                if failure == "missing" and g == 2:
                    continue
                decks = [[], []]
                decks[seat] = deck if failure != "deck" else deck[:-1]
                with gzip.open(
                    folder / f"m{m:04}_g{g}_aseat{seat}.jsonl.gz", "wt"
                ) as stream:
                    for row in [
                        {"event": "start", "decks": decks},
                        {"event": "decision"},
                        {
                            "event": "result",
                            "winner": 2 if g == 1 and m == 1 else seat,
                            "a_seat": seat,
                        },
                    ]:
                        stream.write(json.dumps(row) + "\n")
    if failure == "tally":
        runs[0]["game_w"] = 0
    (tmp_path / "runs.jsonl").write_text("\n".join(map(json.dumps, runs)))
    (tmp_path / "kenv.jsonl").write_text(
        json.dumps(
            {
                "kind": "turn_search",
                "confirmation": "fresh",
                "fresh_pairs": 3,
                "battery_search_module": "bad"
                if failure == "runtime"
                else "battery_v114_search",
            }
        )
    )
    if failure == "none":
        assert check(tmp_path, csv) == {"win": 18, "draw": 4}
    else:
        with pytest.raises(ValueError):
            check(tmp_path, csv)
