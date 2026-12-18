import json
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/agents/task_status.py"


def write_task(
    repo: Path,
    slug: str,
    *,
    milestone: str,
    agent: str,
    risk: str,
    status: str,
    done: str = "null",
) -> Path:
    path = repo / "agent-tasks" / f"{slug}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    content = (
        "---\n"
        f"id: {slug}\n"
        f"title: Task {slug}\n"
        f"milestone: {milestone}\n"
        'plan_sections: ["Overview"]\n'
        "experiments: []\n"
        f"agent: {agent}\n"
        f"risk: {risk}\n"
        f"status: {status}\n"
        'blocked_reason: ""\n'
        "created: 2026-12-18\n"
        f"done: {done}\n"
        "---\n"
        "\n"
        f"# Body for {slug}\n"
        "status: untouched body line\n"
        "done: untouched body line\n"
    )
    path.write_text(content, encoding="utf-8")
    return path


@pytest.fixture
def planted_repo(tmp_path: Path) -> Path:
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    write_task(tmp_path, "foo", milestone="M0", agent="gemini", risk="low", status="todo")
    write_task(tmp_path, "bar", milestone="M0", agent="codex", risk="high", status="in_progress")
    write_task(tmp_path, "baz", milestone="M2", agent="codex", risk="high", status="todo")
    return tmp_path


def run_script(cwd: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        cwd=cwd,
        capture_output=True,
        text=True,
    )


def test_list_and_json_counts(planted_repo: Path) -> None:
    listing = run_script(planted_repo)
    assert listing.returncode == 0
    for task_id in ("foo", "bar", "baz"):
        assert task_id in listing.stdout

    as_json = run_script(planted_repo, "--repo", str(planted_repo), "--json")
    assert as_json.returncode == 0
    payload = json.loads(as_json.stdout)
    assert {task["id"] for task in payload["tasks"]} == {"foo", "bar", "baz"}
    assert payload["counts"] == {
        "codex": {"todo": 1, "in_progress": 1},
        "gemini": {"todo": 1},
    }


def test_set_in_review_changes_only_status_line(planted_repo: Path) -> None:
    foo = planted_repo / "agent-tasks" / "foo.md"
    before = foo.read_text(encoding="utf-8").splitlines(keepends=True)

    result = run_script(planted_repo, "--repo", str(planted_repo), "--set", "foo", "in_review")
    assert result.returncode == 0

    after = foo.read_text(encoding="utf-8").splitlines(keepends=True)
    assert len(before) == len(after)
    diffs = [(idx, old, new) for idx, (old, new) in enumerate(zip(before, after)) if old != new]
    assert diffs == [(8, "status: todo\n", "status: in_review\n")]


def test_set_done_and_todo_updates_done_field(planted_repo: Path) -> None:
    foo = planted_repo / "agent-tasks" / "foo.md"
    today = date.today().isoformat()

    mark_done = run_script(planted_repo, "--repo", str(planted_repo), "--set", "foo", "done")
    assert mark_done.returncode == 0
    done_lines = foo.read_text(encoding="utf-8").splitlines()
    assert "status: done" in done_lines
    assert f"done: {today}" in done_lines

    mark_todo = run_script(planted_repo, "--repo", str(planted_repo), "--set", "foo", "todo")
    assert mark_todo.returncode == 0
    todo_lines = foo.read_text(encoding="utf-8").splitlines()
    assert "status: todo" in todo_lines
    assert "done: null" in todo_lines


def test_unknown_slug_and_invalid_status_exit_1_unchanged(planted_repo: Path) -> None:
    foo = planted_repo / "agent-tasks" / "foo.md"
    original_bytes = foo.read_bytes()

    unknown_slug = run_script(planted_repo, "--repo", str(planted_repo), "--set", "does-not-exist", "done")
    assert unknown_slug.returncode == 1
    assert (unknown_slug.stdout + unknown_slug.stderr).strip()

    bad_status = run_script(planted_repo, "--repo", str(planted_repo), "--set", "foo", "finished")
    assert bad_status.returncode == 1
    assert (bad_status.stdout + bad_status.stderr).strip()

    assert foo.read_bytes() == original_bytes
