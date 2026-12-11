import importlib.util
from pathlib import Path

AGENT = Path(__file__).resolve().parents[1] / "agent" / "main.py"


def load_agent():
    spec = importlib.util.spec_from_file_location("main", AGENT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_main_imports():
    assert AGENT.exists()
    load_agent()
