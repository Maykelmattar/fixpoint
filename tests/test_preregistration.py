import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/fairness/check_preregistration.py"


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    for args in (["init", "-q"], ["config", "user.name", "Test"], ["config", "user.email", "test@example.org"]):
        subprocess.run(["git", *args], cwd=tmp_path, check=True)
    experiment = tmp_path / "experiments/E2"
    experiment.mkdir(parents=True)
    (experiment / "group.yaml").write_text("id: E2\n")
    return tmp_path


def commit(repo: Path) -> None:
    subprocess.run(["git", "add", "."], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-qm", "step"], cwd=repo, check=True)


def register(repo: Path) -> None:
    path = repo / "docs/preregistration/E2.md"
    path.parent.mkdir(parents=True)
    path.write_text("Plan")


def result(repo: Path) -> None:
    path = repo / "experiments/E2/results/a-seed42.json"
    path.parent.mkdir()
    path.write_text("{}")


def check(repo: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, SCRIPT, "experiments/"], cwd=repo, capture_output=True, text=True)


def test_later_result(repo: Path) -> None:
    register(repo)
    commit(repo)
    result(repo)
    assert check(repo).returncode == 0
    commit(repo)
    assert check(repo).returncode == 0


def test_same_commit(repo: Path) -> None:
    register(repo)
    result(repo)
    assert check(repo).returncode == 1
    commit(repo)
    assert check(repo).returncode == 1


def test_missing(repo: Path) -> None:
    result(repo)
    commit(repo)
    run = check(repo)
    assert run.returncode == 1
    assert "E2" in run.stdout + run.stderr
    register(repo)
    commit(repo)
    assert check(repo).returncode == 1


def test_no_results(repo: Path) -> None:
    commit(repo)
    assert check(repo).returncode == 0


def test_registration_on_parallel_branch(repo: Path) -> None:
    commit(repo)
    subprocess.run(["git", "switch", "-qc", "plan"], cwd=repo, check=True)
    register(repo)
    commit(repo)
    subprocess.run(["git", "switch", "-q", "-"], cwd=repo, check=True)
    result(repo)
    commit(repo)
    subprocess.run(["git", "merge", "--no-edit", "plan"], cwd=repo, check=True)
    assert check(repo).returncode == 1
