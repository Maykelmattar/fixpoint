import json
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest
import yaml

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


def parse_front_matter(path: Path) -> dict[str, object]:
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    delimiters = [idx for idx, line in enumerate(lines) if line.rstrip(" \t\r\n") == "---"]
    assert len(delimiters) >= 2
    parsed = yaml.safe_load("".join(lines[delimiters[0] + 1 : delimiters[1]]))
    assert isinstance(parsed, dict)
    return parsed


def test_indented_delimiter_in_multiline_value_does_not_end_front_matter(tmp_path: Path) -> None:
    path = tmp_path / "agent-tasks" / "multi.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    body = "\n# Notes\n---\nstatus: body\n"
    path.write_text(
        "---\n"
        "id: multi\n"
        "title: Multiline blocked reason\n"
        "milestone: M0\n"
        "agent: gemini\n"
        "risk: low\n"
        "status: blocked\n"
        "blocked_reason: |\n"
        "  waiting on upstream\n"
        "  ---\n"
        "  still blocked\n"
        "created: 2026-12-18\n"
        "done: null\n"
        "---\n"
        f"{body}",
        encoding="utf-8",
    )

    as_json = run_script(tmp_path, "--repo", str(tmp_path), "--json")
    assert as_json.returncode == 0
    payload = json.loads(as_json.stdout)
    assert len(payload["tasks"]) == 1
    assert payload["tasks"][0]["blocked_reason"] == "waiting on upstream\n---\nstill blocked\n"
    assert payload["tasks"][0]["done"] is None

    today = date.today().isoformat()
    result = run_script(tmp_path, "--repo", str(tmp_path), "--set", "multi", "done")
    assert result.returncode == 0

    text = path.read_text(encoding="utf-8")
    assert text.endswith(body)
    front_matter = parse_front_matter(path)
    assert front_matter["status"] == "done"
    assert front_matter["done"] == date.today()
    assert front_matter["blocked_reason"] == "waiting on upstream\n---\nstill blocked\n"
    assert f"done: {today}" in text.splitlines()
    assert sum(1 for line in text.splitlines() if line.startswith("done:")) == 1


def test_inline_comment_preserves_preceding_whitespace_and_parses_cleanly(tmp_path: Path) -> None:
    path = tmp_path / "agent-tasks" / "commented.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "---\n"
        "id: commented\n"
        "title: Commented fields\n"
        "milestone: M0\n"
        "agent: gemini\n"
        "risk: low\n"
        "status: todo  # current state\n"
        'blocked_reason: ""\n'
        "created: 2026-12-18\n"
        "done:  # completion date\n"
        "---\n"
        "\n"
        "# Body\n",
        encoding="utf-8",
    )

    today = date.today().isoformat()
    mark_done = run_script(tmp_path, "--repo", str(tmp_path), "--set", "commented", "done")
    assert mark_done.returncode == 0
    done_lines = path.read_text(encoding="utf-8").splitlines()
    assert "status: done  # current state" in done_lines
    assert f"done: {today}  # completion date" in done_lines
    parsed_done = parse_front_matter(path)
    assert parsed_done["status"] == "done"
    assert parsed_done["done"] == date.today()

    mark_todo = run_script(tmp_path, "--repo", str(tmp_path), "--set", "commented", "todo")
    assert mark_todo.returncode == 0
    todo_lines = path.read_text(encoding="utf-8").splitlines()
    assert "status: todo  # current state" in todo_lines
    assert "done: null  # completion date" in todo_lines
    parsed_todo = parse_front_matter(path)
    assert parsed_todo["status"] == "todo"
    assert parsed_todo["done"] is None


def test_missing_done_field_inserted_for_done_and_non_done_statuses(tmp_path: Path) -> None:
    tasks_dir = tmp_path / "agent-tasks"
    tasks_dir.mkdir(parents=True, exist_ok=True)
    template = (
        "---\n"
        "id: {slug}\n"
        "title: Missing done\n"
        "milestone: M0\n"
        "agent: gemini\n"
        "risk: low\n"
        "status: todo\n"
        "created: 2026-12-18\n"
        "---\n"
        "\n"
        "# Body for {slug}\n"
    )
    non_done_path = tasks_dir / "missing_non_done.md"
    done_path = tasks_dir / "missing_done.md"
    non_done_path.write_text(template.format(slug="missing_non_done"), encoding="utf-8")
    done_path.write_text(template.format(slug="missing_done"), encoding="utf-8")

    res_non_done = run_script(tmp_path, "--repo", str(tmp_path), "--set", "missing_non_done", "in_progress")
    assert res_non_done.returncode == 0
    non_done_lines = non_done_path.read_text(encoding="utf-8").splitlines()
    assert "status: in_progress" in non_done_lines
    assert "done: null" in non_done_lines
    parsed_non_done = parse_front_matter(non_done_path)
    assert parsed_non_done["status"] == "in_progress"
    assert parsed_non_done["done"] is None

    today = date.today().isoformat()
    res_done = run_script(tmp_path, "--repo", str(tmp_path), "--set", "missing_done", "done")
    assert res_done.returncode == 0
    done_lines = done_path.read_text(encoding="utf-8").splitlines()
    assert "status: done" in done_lines
    assert f"done: {today}" in done_lines
    parsed_done = parse_front_matter(done_path)
    assert parsed_done["status"] == "done"
    assert parsed_done["done"] == date.today()


@pytest.mark.parametrize(
    "status_block",
    [
        "status: |\n  todo\n",
        "status: |-\n  todo\n",
        "status: |2-\n  todo\n",
        "status: >\n  todo\n",
        "status: >+2  # folded block\n  todo\n",
        "status: |-\n",
    ],
)
def test_set_refuses_status_block_scalar(tmp_path: Path, status_block: str) -> None:
    path = tmp_path / "agent-tasks" / "status_block.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "---\n"
        "id: status_block\n"
        "title: Status block scalar\n"
        "milestone: M0\n"
        "agent: gemini\n"
        "risk: low\n"
        f"{status_block}"
        "created: 2026-12-18\n"
        "done: null\n"
        "---\n"
        "\n"
        "# Body\n",
        encoding="utf-8",
    )
    original_bytes = path.read_bytes()

    result = run_script(tmp_path, "--repo", str(tmp_path), "--set", "status_block", "in_review")
    assert result.returncode == 1
    assert (result.stdout + result.stderr).strip()
    assert path.read_bytes() == original_bytes


@pytest.mark.parametrize(
    "done_block",
    [
        "done: |\n  2026-12-18\n",
        "done: |-\n  2026-12-18\n",
        "done: >2-\n  2026-12-18\n",
        "done: >+  # folded block\n  null\n",
        "done: >\n",
    ],
)
def test_set_refuses_done_block_scalar(tmp_path: Path, done_block: str) -> None:
    path = tmp_path / "agent-tasks" / "done_block.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "---\n"
        "id: done_block\n"
        "title: Done block scalar\n"
        "milestone: M0\n"
        "agent: gemini\n"
        "risk: low\n"
        "status: todo\n"
        "created: 2026-12-18\n"
        f"{done_block}"
        "---\n"
        "\n"
        "# Body\n",
        encoding="utf-8",
    )
    original_bytes = path.read_bytes()

    result = run_script(tmp_path, "--repo", str(tmp_path), "--set", "done_block", "done")
    assert result.returncode == 1
    assert (result.stdout + result.stderr).strip()
    assert path.read_bytes() == original_bytes


@pytest.mark.parametrize(
    "status_block",
    [
        "status: in\n  progress\n",
        "status:\n  todo\n",
        "status: todo\n\n  continued\n",
        'status: "in\n  # progress"\n',
    ],
)
def test_set_refuses_status_with_continuation_line(tmp_path: Path, status_block: str) -> None:
    path = tmp_path / "agent-tasks" / "status_cont.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "---\n"
        "id: status_cont\n"
        "title: Status continuation\n"
        "milestone: M0\n"
        "agent: gemini\n"
        "risk: low\n"
        f"{status_block}"
        "created: 2026-12-18\n"
        "done: null\n"
        "---\n"
        "\n"
        "# Body\n",
        encoding="utf-8",
    )
    original_bytes = path.read_bytes()

    result = run_script(tmp_path, "--repo", str(tmp_path), "--set", "status_cont", "in_review")
    assert result.returncode == 1
    assert (result.stdout + result.stderr).strip()
    assert path.read_bytes() == original_bytes


def test_set_refuses_done_with_continuation_line(tmp_path: Path) -> None:
    path = tmp_path / "agent-tasks" / "done_cont.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "---\n"
        "id: done_cont\n"
        "title: Done continuation\n"
        "milestone: M0\n"
        "agent: gemini\n"
        "risk: low\n"
        "status: todo\n"
        "created: 2026-12-18\n"
        "done:\n"
        "  2026-12-18\n"
        "---\n"
        "\n"
        "# Body\n",
        encoding="utf-8",
    )
    original_bytes = path.read_bytes()

    result = run_script(tmp_path, "--repo", str(tmp_path), "--set", "done_cont", "done")
    assert result.returncode == 1
    assert (result.stdout + result.stderr).strip()
    assert path.read_bytes() == original_bytes


def test_set_refuses_quoted_multiline_value_containing_unindented_status(tmp_path: Path) -> None:
    path = tmp_path / "agent-tasks" / "quoted_multi.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "---\n"
        "id: quoted_multi\n"
        "title: Quoted multiline blocked reason\n"
        "milestone: M0\n"
        "agent: gemini\n"
        "risk: low\n"
        "status: blocked\n"
        'blocked_reason: "waiting on upstream\n'
        "status: waiting\n"
        'still waiting"\n'
        "created: 2026-12-18\n"
        "done: null\n"
        "---\n"
        "\n"
        "# Body\n",
        encoding="utf-8",
    )
    assert parse_front_matter(path)["blocked_reason"] == "waiting on upstream status: waiting still waiting"
    original_bytes = path.read_bytes()

    result = run_script(tmp_path, "--repo", str(tmp_path), "--set", "quoted_multi", "in_review")
    assert result.returncode == 1
    assert (result.stdout + result.stderr).strip()
    assert path.read_bytes() == original_bytes


def test_set_refuses_indented_front_matter_mapping(tmp_path: Path) -> None:
    path = tmp_path / "agent-tasks" / "indented_map.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "---\n"
        "  id: indented_map\n"
        "  title: Indented mapping\n"
        "  milestone: M0\n"
        "  agent: gemini\n"
        "  risk: low\n"
        "  status: todo\n"
        "  created: 2026-12-18\n"
        "  done: null\n"
        "---\n"
        "\n"
        "# Body\n",
        encoding="utf-8",
    )
    assert parse_front_matter(path)["status"] == "todo"
    original_bytes = path.read_bytes()

    result = run_script(tmp_path, "--repo", str(tmp_path), "--set", "indented_map", "in_review")
    assert result.returncode == 1
    assert (result.stdout + result.stderr).strip()
    assert path.read_bytes() == original_bytes


@pytest.mark.parametrize(
    ("status_line", "done_line", "target_status"),
    [
        ('"status": todo\n', "done: null\n", "in_review"),
        ("'status': todo\n", "done: null\n", "in_review"),
        ("status: todo\n", '"done": null\n', "done"),
    ],
)
def test_set_refuses_quoted_status_or_done_keys(
    tmp_path: Path, status_line: str, done_line: str, target_status: str
) -> None:
    path = tmp_path / "agent-tasks" / "quoted_key.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "---\n"
        "id: quoted_key\n"
        "title: Quoted key\n"
        "milestone: M0\n"
        "agent: gemini\n"
        "risk: low\n"
        f"{status_line}"
        "created: 2026-12-18\n"
        f"{done_line}"
        "---\n"
        "\n"
        "# Body\n",
        encoding="utf-8",
    )
    assert parse_front_matter(path)["status"] == "todo"
    original_bytes = path.read_bytes()

    result = run_script(tmp_path, "--repo", str(tmp_path), "--set", "quoted_key", target_status)
    assert result.returncode == 1
    assert (result.stdout + result.stderr).strip()
    assert path.read_bytes() == original_bytes


def test_set_refuses_quoted_multiline_status_with_unindented_hash(tmp_path: Path) -> None:
    path = tmp_path / "agent-tasks" / "round4_repro.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "---\n"
        "id: round4_repro\n"
        "title: Quoted multiline status with unindented hash\n"
        "milestone: M0\n"
        "agent: gemini\n"
        "risk: low\n"
        'status: "todo\n'
        '# waiting"\n'
        "created: 2026-12-18\n"
        "done: null\n"
        "---\n"
        "\n"
        "# Body\n",
        encoding="utf-8",
    )
    assert parse_front_matter(path)["status"] == "todo # waiting"
    original_bytes = path.read_bytes()

    result = run_script(tmp_path, "--repo", str(tmp_path), "--set", "round4_repro", "in_review")
    assert result.returncode == 1
    assert (result.stdout + result.stderr).strip()
    assert path.read_bytes() == original_bytes


@pytest.mark.parametrize(
    "status_block",
    [
        'status: "todo"\n  # indented comment\n',
        "status: todo\n  # indented comment\n",
    ],
)
def test_set_refuses_status_followed_by_indented_comment(tmp_path: Path, status_block: str) -> None:
    path = tmp_path / "agent-tasks" / "indented_comment.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "---\n"
        "id: indented_comment\n"
        "title: Status followed by indented comment\n"
        "milestone: M0\n"
        "agent: gemini\n"
        "risk: low\n"
        f"{status_block}"
        "created: 2026-12-18\n"
        "done: null\n"
        "---\n"
        "\n"
        "# Body\n",
        encoding="utf-8",
    )
    assert parse_front_matter(path)["status"] == "todo"
    original_bytes = path.read_bytes()

    result = run_script(tmp_path, "--repo", str(tmp_path), "--set", "indented_comment", "in_review")
    assert result.returncode == 1
    assert (result.stdout + result.stderr).strip()
    assert path.read_bytes() == original_bytes


@pytest.mark.parametrize(
    "status_line",
    [
        "status:\n",
        "status:  # empty\n",
    ],
)
def test_set_refuses_empty_status_field(tmp_path: Path, status_line: str) -> None:
    path = tmp_path / "agent-tasks" / "empty_status.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "---\n"
        "id: empty_status\n"
        "title: Empty status\n"
        "milestone: M0\n"
        "agent: gemini\n"
        "risk: low\n"
        f"{status_line}"
        "created: 2026-12-18\n"
        "done: null\n"
        "---\n"
        "\n"
        "# Body\n",
        encoding="utf-8",
    )
    assert parse_front_matter(path)["status"] is None
    original_bytes = path.read_bytes()

    result = run_script(tmp_path, "--repo", str(tmp_path), "--set", "empty_status", "in_review")
    assert result.returncode == 1
    assert (result.stdout + result.stderr).strip()
    assert path.read_bytes() == original_bytes


def test_set_accepts_empty_done_field(tmp_path: Path) -> None:
    path = tmp_path / "agent-tasks" / "empty_done.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "---\n"
        "id: empty_done\n"
        "title: Empty done\n"
        "milestone: M0\n"
        "agent: gemini\n"
        "risk: low\n"
        "status: todo\n"
        "created: 2026-12-18\n"
        "done:\n"
        "---\n"
        "\n"
        "# Body\n",
        encoding="utf-8",
    )

    today = date.today().isoformat()
    mark_done = run_script(tmp_path, "--repo", str(tmp_path), "--set", "empty_done", "done")
    assert mark_done.returncode == 0
    assert f"done: {today}" in path.read_text(encoding="utf-8").splitlines()
    assert parse_front_matter(path)["done"] == date.today()
