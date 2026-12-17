"""tools/v11_bundle.py kenv: the stage 3 gate on the search log written inside Kaggle's environment."""

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def run(tmp_path, records, runs):
    log, rj = tmp_path / "kenv.jsonl", tmp_path / "runs.jsonl"
    log.write_text("\n".join(json.dumps(r) for r in records) + "\n")
    rj.write_text("\n".join(json.dumps(r) for r in runs) + "\n")
    return subprocess.run([sys.executable, str(ROOT / "tools" / "v11_bundle.py"), "kenv", str(log), "--runs", str(rj),
                           "--max-game-s", "300"], capture_output=True, text=True, check=False)


TS = {"kind": "turn_search", "leaves": 40, "leaf_errors": 0, "errors": {}, "move_model": True, "belief": True}
TWO = {"leaf": {"n": 12}, "errors": {}, "move_model": True, "belief": True}
GAME = {"env": "kaggle", "b": "first", "game_s_max": 120.0, "errors_a": 0}


def test_passes_with_scored_leaves_models_and_fast_games(tmp_path):
    r = run(tmp_path, [TS, TWO, {"kind": "turn_search", "skipped": "one candidate"}], [GAME])
    assert r.returncode == 0, r.stdout


def test_fails_on_errors_missing_models_slow_games_or_no_leaves(tmp_path):
    assert run(tmp_path, [{**TS, "leaf_errors": 2}], [GAME]).returncode == 1
    assert run(tmp_path, [{**TS, "errors": {"boom": 1}}], [GAME]).returncode == 1
    assert run(tmp_path, [{**TS, "move_model": False}], [GAME]).returncode == 1
    assert run(tmp_path, [TS], [{**GAME, "game_s_max": 400.0}]).returncode == 1
    assert run(tmp_path, [{"kind": "turn_search", "skipped": "x"}], [GAME]).returncode == 1
    assert run(tmp_path, [TS], []).returncode == 1
