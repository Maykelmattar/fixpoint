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


def test_registration_reinstated_after_result(repo: Path) -> None:
    register(repo)
    commit(repo)
    result(repo)
    commit(repo)
    plan = repo / "docs/preregistration/E2.md"
    plan.unlink()
    commit(repo)
    (repo / "experiments/E2/results/a-seed43.json").write_text("{}")
    commit(repo)
    plan.write_text("Plan")
    commit(repo)
    run = check(repo)
    assert run.returncode == 1
    assert "a-seed43.json" in run.stdout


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


def test_deleted_result_before_registration(repo: Path) -> None:
    result(repo)
    commit(repo)
    (repo / "experiments/E2/results/a-seed42.json").unlink()
    commit(repo)
    register(repo)
    commit(repo)
    (repo / "experiments/E2/results/b-seed43.json").write_text("{}")
    commit(repo)
    run = check(repo)
    assert run.returncode == 1
    assert "a-seed42.json" in run.stdout


def test_same_result_added_on_two_branches(repo: Path) -> None:
    commit(repo)
    subprocess.run(["git", "switch", "-qc", "early"], cwd=repo, check=True)
    result(repo)
    commit(repo)
    subprocess.run(["git", "switch", "-q", "-"], cwd=repo, check=True)
    register(repo)
    commit(repo)
    result(repo)
    commit(repo)
    subprocess.run(["git", "merge", "--no-edit", "early"], cwd=repo, check=True)
    assert check(repo).returncode == 1


def test_deleted_experiment_with_unregistered_result(repo: Path) -> None:
    path = repo / "experiments/E2/results/archive/score.txt"
    path.parent.mkdir(parents=True)
    path.write_text("0.5")
    commit(repo)
    subprocess.run(["git", "rm", "-qr", "experiments/E2"], cwd=repo, check=True)
    commit(repo)
    run = check(repo)
    assert run.returncode == 1
    assert "E2" in run.stdout
