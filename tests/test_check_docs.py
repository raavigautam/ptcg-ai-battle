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


def test_hook_refreshes_a_stale_base(tmp_path, monkeypatch):
    """A stale origin/main made merged work look new; the hook fetches it first."""
    import subprocess

    def git(*args, cwd):
        subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)

    remote, clone = tmp_path / "remote", tmp_path / "clone"
    git("init", "-q", "-b", "main", str(remote), cwd=tmp_path)
    git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "a", cwd=remote)
    git("clone", "-q", str(remote), str(clone), cwd=tmp_path)
    (remote / "merged.txt").write_text("x")
    git("add", "merged.txt", cwd=remote)
    git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "b", cwd=remote)
    git("pull", "-q", "origin", "main", cwd=clone)  # HEAD has b; origin/main ref refreshed too
    git("update-ref", "refs/remotes/origin/main", "HEAD~1", cwd=clone)  # make the copy stale

    monkeypatch.chdir(clone)
    assert cd.changes_since("origin/main", include_worktree=False)[0] == ["merged.txt"]
    cd.refresh_base("origin/main")
    assert cd.changes_since("origin/main", include_worktree=False)[0] == []
    cd.refresh_base("main")  # no remote part: does nothing, no error
