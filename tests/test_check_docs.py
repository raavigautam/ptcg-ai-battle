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


def _repo(tmp_path, frozen, docs):
    for v in frozen:
        (tmp_path / "agents" / f"v{v}").mkdir(parents=True)
    (tmp_path / "docs" / "strategy").mkdir(parents=True)
    for v in docs:
        (tmp_path / "docs" / "strategy" / f"v{v}.md").write_text("plan")
    return tmp_path


def test_agent_work_needs_next_versions_strategy_doc(tmp_path):
    root = _repo(tmp_path, frozen=[1, 2, 3], docs=[])
    assert cd.next_version(root) == 4
    assert cd.missing_strategy(["agent/main.py"], root)
    assert cd.missing_strategy(["agent/deck.csv"], root)
    root = _repo(tmp_path / "b", frozen=[1, 2, 3], docs=[4])
    assert not cd.missing_strategy(["agent/main.py", "evals/x.md"], root)


def test_freezing_a_version_needs_its_strategy_doc(tmp_path):
    root = _repo(tmp_path, frozen=[1, 2, 3], docs=[4])
    assert cd.missing_strategy(["agents/v5/main.py"], root)
    assert not cd.missing_strategy(["agents/v4/main.py"], root)
    assert not cd.missing_strategy(["tools/narrate.py", "README.md"], root)


def test_real_repo_has_a_strategy_doc_for_the_version_in_progress():
    assert not cd.missing_strategy(["agent/main.py"])
