"""Two agents in one process each keep their own helper modules (v10 vs v9 differ in
policy_features.py); Kaggle runs each agent alone, the local runner must not mix them."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from run_matches import load_like_kaggle


def make_agent(folder: Path, value: int) -> Path:
    folder.mkdir()
    (folder / "helper_mod_v10test.py").write_text(f"VALUE = {value}\n")
    (folder / "main.py").write_text("import helper_mod_v10test\n\ndef agent(obs, configuration=None):\n"
                                    "    return helper_mod_v10test.VALUE\n")
    return folder / "main.py"


def test_each_agent_keeps_its_own_helper_modules(tmp_path):
    a = load_like_kaggle(str(make_agent(tmp_path / "a", 1)))
    b = load_like_kaggle(str(make_agent(tmp_path / "b", 2)))
    assert a["__agent__"]({}) == 1 and b["__agent__"]({}) == 2
    assert "helper_mod_v10test" not in sys.modules
    assert str(tmp_path / "a") not in sys.path and str(tmp_path / "b") not in sys.path


def test_v9_and_v8_load_side_by_side():
    v9 = load_like_kaggle(str(ROOT / "agents" / "v9" / "main.py"))
    v8 = load_like_kaggle(str(ROOT / "agents" / "v8" / "main.py"))
    assert v9["search_core"] is not v8["search_core"]
