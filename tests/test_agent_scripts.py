import os
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]


def git(repo: Path, *args: str) -> str:
    return subprocess.check_output(["git", *args], cwd=repo, text=True).strip()


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    git(tmp_path, "init", "-q", "-b", "main")
    git(tmp_path, "config", "user.name", "Test")
    git(tmp_path, "config", "user.email", "test@example.org")
    return tmp_path


def test_ci_test_job_has_full_history() -> None:
    workflow = yaml.safe_load((ROOT / ".github/workflows/ci.yml").read_text())
    steps = workflow["jobs"]["test"]["steps"]
    checkout = next(step for step in steps if step.get("uses", "").startswith("actions/checkout@"))
    assert checkout["with"]["fetch-depth"] == 0


@pytest.mark.parametrize(
    ("path", "allowed"),
    [
        ("docs/.env", False),
        ("tests/fixtures/credentials.json", False),
        ("docs/weights.safetensors", False),
        ("tests/fixtures/data/model.PT", False),
        ("tests/fixtures/data/x.json", True),
        ("docs/outputs/x.json", True),
        ("data/x.json", False),
        ("src/fixpoint/tokenizer.py", True),
        ("docs/decisions/2026-12-20-token-budget.md", True),
        ("configs/hf_token.txt", False),
        ("keys/api-token", False),
        ("deploy/github.token", False),
        ("docs/api_key.txt", False),
        ("tests/fixtures/private.PEM", False),
        ("deploy/server.key", False),
        ("keys/id_rsa", False),
        ("keys/id_ed25519.backup", False),
        ("docs/keyboard.md", True),
    ],
)
def test_guard_staged(repo: Path, path: str, allowed: bool) -> None:
    file = repo / path
    file.parent.mkdir(parents=True)
    file.write_text("fixture")
    git(repo, "add", "-f", path)
    result = subprocess.run([ROOT / "scripts/agents/guard-staged.sh"], cwd=repo, capture_output=True, text=True)
    assert result.returncode == (0 if allowed else 1)
    assert git(repo, "diff", "--cached", "--name-only") == (path if allowed else "")
    if not allowed:
        assert path in result.stderr


@pytest.mark.parametrize("in_app", [False, True])
def test_review_rotates_reports_and_identifies_revision(repo: Path, in_app: bool) -> None:
    for name in ("configs/agents.env", ".github/REVIEW_PROMPT.md"):
        (repo / name).parent.mkdir()
        (repo / name).write_text((ROOT / name).read_text())
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "Base")
    git(repo, "remote", "add", "origin", ".")
    git(repo, "switch", "-qc", "codex/foo")
    (repo / "change").write_text("new")
    git(repo, "add", "change")
    git(repo, "commit", "-qm", "Revision")
    sha = git(repo, "rev-parse", "HEAD")
    git(repo, "switch", "-q", "main")

    reports = repo / "reviews/codex__foo"
    reports.mkdir(parents=True)
    old = "VERDICT: APPROVE\n"
    for name in ("gemini", "codex", "claude"):
        (reports / f"{name}.md").write_text(old)
    # Stub all three CLIs, including Codex's output-file option.
    tools = repo / ".local/bin"
    tools.mkdir(parents=True)
    for name in ("agy", "codex", "claude"):
        script = tools / name
        script.write_text(
            "#!/bin/sh\n"
            'if [ "$(basename "$0")" = codex ]; then\n'
            '  while [ "$#" -gt 0 ] && [ "$1" != -o ]; do shift; done\n'
            '  exec > "$2"\n'
            "fi\n"
            'echo "VERDICT: REQUEST_CHANGES"\n'
        )
        script.chmod(0o755)
    env = {**os.environ, "HOME": str(repo), "BASE": "origin/main", "CLAUDECODE": "1" if in_app else "",
           "CODEX_AVAILABLE": "1"}
    skipped = subprocess.run(
        [ROOT / "scripts/agents/review.sh", "codex/foo", "codex"],
        cwd=repo, env={**env, "CODEX_AVAILABLE": "0"}, text=True, capture_output=True, check=True,
    )
    assert "skipping codex: not available" in skipped.stderr
    assert (reports / "codex.md").read_text() == old  # untouched when Codex is unavailable
    run = subprocess.run(
        [ROOT / "scripts/agents/review.sh", "codex/foo", "gemini", "codex", "claude"],
        cwd=repo,
        env=env,
        text=True,
        capture_output=True,
        check=True,
    )
    for name in ("gemini", "codex", "claude"):
        assert (reports / f"{name}.prev.md").read_text() == old
        report = reports / f"{name}.md"
        if in_app and name == "claude":
            assert not report.exists()
            assert "Claude review pending" in run.stderr
            assert f"Reviewed: {sha}" in run.stderr
        else:
            assert report.read_text().splitlines() == [f"Reviewed: {sha}", "VERDICT: REQUEST_CHANGES"]
    assert sha in run.stdout and "APPROVE" not in run.stdout
    assert run.stdout.count("REQUEST_CHANGES") == (2 if in_app else 3)


def test_dispatch_refuses_codex_before_creating_anything(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    (repo / "configs").mkdir()
    (repo / "configs/agents.env").write_text((ROOT / "configs/agents.env").read_text())
    env = {k: v for k, v in os.environ.items() if k != "CODEX_AVAILABLE"}
    run = subprocess.run([ROOT / "scripts/agents/dispatch.sh", "codex", "foo"], cwd=repo, env=env,
                         text=True, capture_output=True, check=False)
    assert run.returncode == 1 and "Codex is not available" in run.stderr
    assert not (tmp_path / "repo-wt").exists()
