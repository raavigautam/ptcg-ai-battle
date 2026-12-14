"""tools/check_docs.py: which changes need which doc."""

import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location("check_docs", Path(__file__).resolve().parents[1] / "tools" / "check_docs.py")
cd = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cd)


def test_deck_change_needs_deck_doc():
    assert cd.missing_docs(["agent/deck.csv"], ["v1"])
    assert not cd.missing_docs(["agent/deck.csv", "docs/deck.md"], ["v1"])


def test_run_infra_needs_architecture_doc():
    assert cd.missing_docs(["railway/Dockerfile"], [""])
    assert not cd.missing_docs(["railway/Dockerfile", "docs/architecture.md"], [""])


def test_agent_change_needs_eval_record():
    assert cd.missing_docs(["agent/main.py"], [""])
    assert not cd.missing_docs(["agent/main.py", "evals/2026-12-14_v1-first-run.md"], [""])


def test_waiver_and_unrelated_files():
    assert not cd.missing_docs(["agent/main.py"], ["Fix a typo\n\nDocs: none needed"])
    assert not cd.missing_docs(["tests/test_agent.py", "tools/narrate.py", "README.md"], [""])
