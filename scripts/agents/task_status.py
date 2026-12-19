#!/usr/bin/env python3
"""Inspect and update agent task specs in agent-tasks/*.md."""

import argparse
import json
import re
import subprocess
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any

import yaml

VALID_STATUSES = ("todo", "in_progress", "in_review", "done", "blocked")


def find_repo_root(repo_arg: str | None) -> Path:
    if repo_arg is not None:
        return Path(repo_arg).resolve()
    try:
        output = subprocess.check_output(
            ["git", "rev-parse", "--show-toplevel"],
            text=True,
            stderr=subprocess.PIPE,
        ).strip()
    except (OSError, subprocess.CalledProcessError) as exc:
        detail = exc.stderr.strip() if isinstance(exc, subprocess.CalledProcessError) and exc.stderr else str(exc)
        print(f"Error: could not determine repository root: {detail}", file=sys.stderr)
        sys.exit(1)
    return Path(output).resolve()


def find_front_matter_bounds(lines: list[str]) -> tuple[int, int] | None:
    delimiters = [idx for idx, line in enumerate(lines) if line.rstrip(" \t\r\n") == "---"]
    if len(delimiters) < 2:
        return None
    return delimiters[0], delimiters[1]


def normalize_json(value: Any) -> Any:
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, dict):
        return {str(k): normalize_json(v) for k, v in value.items()}
    if isinstance(value, list):
        return [normalize_json(v) for v in value]
    return value


def load_tasks(repo: Path) -> list[dict[str, Any]]:
    tasks_dir = repo / "agent-tasks"
    if not tasks_dir.is_dir():
        return []
    tasks: list[dict[str, Any]] = []
    for path in sorted(tasks_dir.glob("*.md")):
        with path.open("r", encoding="utf-8", newline="") as handle:
            lines = handle.read().splitlines(keepends=True)
        bounds = find_front_matter_bounds(lines)
        if bounds is None:
            continue
        start, end = bounds
        parsed = yaml.safe_load("".join(lines[start + 1 : end]))
        if not isinstance(parsed, dict):
            continue
        task = normalize_json(parsed)
        task.setdefault("id", path.stem)
        task.setdefault("milestone", "")
        task.setdefault("agent", "")
        task.setdefault("risk", "")
        task.setdefault("status", "")
        tasks.append(task)
    tasks.sort(key=lambda item: (str(item.get("milestone", "")), str(item.get("id", ""))))
    return tasks


def compute_counts(tasks: list[dict[str, Any]]) -> dict[str, dict[str, int]]:
    raw: dict[str, dict[str, int]] = {}
    for task in tasks:
        agent = str(task.get("agent") or "unassigned")
        status = str(task.get("status") or "unknown")
        raw.setdefault(agent, {})
        raw[agent][status] = raw[agent].get(status, 0) + 1
    status_rank = {status: idx for idx, status in enumerate(VALID_STATUSES)}
    return {
        agent: dict(
            sorted(
                status_counts.items(),
                key=lambda kv: (status_rank.get(kv[0], len(VALID_STATUSES)), kv[0]),
            )
        )
        for agent, status_counts in sorted(raw.items())
    }


def format_grid(headers: list[str], rows: list[list[str]]) -> list[str]:
    widths = [len(h) for h in headers]
    for row in rows:
        for idx, cell in enumerate(row):
            widths[idx] = max(widths[idx], len(cell))
    lines = [
        "  ".join(header.ljust(widths[idx]) for idx, header in enumerate(headers)).rstrip(),
        "  ".join("-" * widths[idx] for idx in range(len(headers))).rstrip(),
    ]
    for row in rows:
        lines.append("  ".join(cell.ljust(widths[idx]) for idx, cell in enumerate(row)).rstrip())
    return lines


def format_table(tasks: list[dict[str, Any]], counts: dict[str, dict[str, int]]) -> str:
    if not tasks:
        return "No tasks found.\n"

    sections: list[str] = []
    by_milestone: dict[str, list[dict[str, Any]]] = {}
    for task in tasks:
        milestone = str(task.get("milestone") or "(none)")
        by_milestone.setdefault(milestone, []).append(task)

    for milestone, group in by_milestone.items():
        rows = [
            [
                str(task.get("id", "")),
                str(task.get("agent", "")),
                str(task.get("risk", "")),
                str(task.get("status", "")),
            ]
            for task in group
        ]
        block = [f"Milestone: {milestone}", *format_grid(["id", "agent", "risk", "status"], rows)]
        sections.append("\n".join(block))

    extra_statuses = sorted(
        {status for status_map in counts.values() for status in status_map if status not in VALID_STATUSES}
    )
    status_columns = [*VALID_STATUSES, *extra_statuses]
    count_rows = [
        [agent, *(str(status_map.get(status, 0)) for status in status_columns), str(sum(status_map.values()))]
        for agent, status_map in counts.items()
    ]
    count_block = ["Counts:", *format_grid(["agent", *status_columns, "total"], count_rows)]
    sections.append("\n".join(count_block))
    return "\n\n".join(sections) + "\n"


YAML_PROPERTIES_RE = re.compile(r"^(?:(?:!\S*|&\S+)[ \t]+)*")
BLOCK_SCALAR_RE = re.compile(r"^[|>]\S*$")


class UniqueKeySafeLoader(yaml.SafeLoader):
    pass


def _construct_unique_mapping(
    loader: UniqueKeySafeLoader,
    node: yaml.MappingNode,
    deep: bool = False,
) -> dict[Any, Any]:
    loader.flatten_mapping(node)
    mapping: dict[Any, Any] = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        try:
            exists = key in mapping
        except TypeError as exc:
            raise yaml.constructor.ConstructorError(
                "while constructing a mapping",
                node.start_mark,
                "found unhashable key",
                key_node.start_mark,
            ) from exc
        if exists:
            raise yaml.constructor.ConstructorError(
                "while constructing a mapping",
                node.start_mark,
                f"found duplicate key {key!r}",
                key_node.start_mark,
            )
        mapping[key] = loader.construct_object(value_node, deep=deep)
    return mapping


UniqueKeySafeLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG,
    _construct_unique_mapping,
)


def parse_front_matter_mapping(front_matter_text: str) -> dict[Any, Any] | None:
    try:
        parsed = yaml.load(front_matter_text, Loader=UniqueKeySafeLoader)
    except yaml.YAMLError:
        return None
    if not isinstance(parsed, dict):
        return None
    return parsed


def yaml_values_equal(left: Any, right: Any) -> bool:
    if type(left) is not type(right):
        return False
    if isinstance(left, dict):
        if len(left) != len(right):
            return False
        for key, value in left.items():
            if key not in right or not yaml_values_equal(value, right[key]):
                return False
        return {(type(k), k) for k in left} == {(type(k), k) for k in right}
    if isinstance(left, list):
        return len(left) == len(right) and all(yaml_values_equal(a, b) for a, b in zip(left, right))
    return bool(left == right)


def validate_updated_task_text(
    original_lines: list[str],
    original_bounds: tuple[int, int],
    original_front_matter: dict[Any, Any],
    new_text: str,
    *,
    status: str,
    expected_done: date | None,
) -> bool:
    new_lines = new_text.splitlines(keepends=True)
    new_bounds = find_front_matter_bounds(new_lines)
    if new_bounds is None:
        return False

    orig_start, orig_end = original_bounds
    new_start, new_end = new_bounds

    orig_prefix = "".join(original_lines[: orig_start + 1]).encode("utf-8")
    new_prefix = "".join(new_lines[: new_start + 1]).encode("utf-8")
    if new_prefix != orig_prefix:
        return False

    orig_body = "".join(original_lines[orig_end:]).encode("utf-8")
    new_body = "".join(new_lines[new_end:]).encode("utf-8")
    if new_body != orig_body:
        return False

    new_front_matter = parse_front_matter_mapping("".join(new_lines[new_start + 1 : new_end]))
    if new_front_matter is None:
        return False

    expected_front_matter = dict(original_front_matter)
    expected_front_matter["status"] = status
    expected_front_matter["done"] = expected_done
    return yaml_values_equal(new_front_matter, expected_front_matter)


def parse_front_matter_field(line: str, key: str) -> tuple[str, str, str, str] | None:
    match_eol = re.search(r"(\r\n|\n|\r)$", line)
    eol = match_eol.group(1) if match_eol else ""
    body = line[: len(line) - len(eol)]
    prefix = f"{key}:"
    if not body.startswith(prefix):
        return None
    rest = body[len(prefix) :]
    if rest and rest[0] not in (" ", "\t"):
        return None

    empty_comment = re.match(r"^([ \t]+#.*)$", rest)
    if empty_comment:
        return " ", "", empty_comment.group(1), eol

    match = re.match(r"^([ \t]*)(\S(?:.*?\S)?)?([ \t]+#.*|[ \t]*)$", rest)
    if match is None:
        return None
    sep, old_value, suffix = match.groups()
    if not old_value:
        return " ", "", "", eol
    return sep, old_value, suffix, eol


def strip_yaml_properties(value: str) -> str:
    return YAML_PROPERTIES_RE.sub("", value, count=1)


def is_block_scalar_value(value: str) -> bool:
    return bool(BLOCK_SCALAR_RE.match(strip_yaml_properties(value)))


def has_indented_continuation(lines: list[str], idx: int, end: int, *, allow_indented_hash: bool = False) -> bool:
    for next_idx in range(idx + 1, end):
        next_line = lines[next_idx]
        stripped = next_line.strip(" \t\r\n")
        if not stripped:
            continue
        is_indented = next_line[0] in (" ", "\t")
        if stripped.startswith("#") and not (is_indented and allow_indented_hash):
            continue
        return is_indented
    return False


def format_front_matter_line(key: str, sep: str, value: str, suffix: str, eol: str) -> str:
    return f"{key}:{sep}{value}{suffix}{eol}"


def set_task_status(repo: Path, slug: str, status: str) -> int:
    if status not in VALID_STATUSES:
        allowed = ", ".join(VALID_STATUSES)
        print(f"Error: invalid status '{status}' (expected one of: {allowed})", file=sys.stderr)
        return 1

    tasks_dir = (repo / "agent-tasks").resolve()
    if not slug or Path(slug).name != slug or slug in (".", ".."):
        print(f"Error: unknown task slug '{slug}'", file=sys.stderr)
        return 1

    path = (tasks_dir / f"{slug}.md").resolve()
    if path.parent != tasks_dir or not path.is_file():
        print(f"Error: unknown task slug '{slug}' ({tasks_dir / f'{slug}.md'} not found)", file=sys.stderr)
        return 1

    with path.open("r", encoding="utf-8", newline="") as handle:
        text = handle.read()
    original_lines = text.splitlines(keepends=True)
    bounds = find_front_matter_bounds(original_lines)
    if bounds is None:
        print(f"Error: missing YAML front matter in {path}", file=sys.stderr)
        return 1

    start, end = bounds
    original_front_matter = parse_front_matter_mapping("".join(original_lines[start + 1 : end]))
    if original_front_matter is None:
        print(f"Error: invalid YAML front matter in {path}", file=sys.stderr)
        return 1

    today = date.today()
    done_value = today.isoformat() if status == "done" else "null"
    expected_done: date | None = today if status == "done" else None

    lines = list(original_lines)
    found_status = False
    found_done = False

    for idx in range(start + 1, end):
        for key, new_value in (("status", status), ("done", done_value)):
            parsed = parse_front_matter_field(lines[idx], key)
            if parsed is None:
                continue
            sep, old_value, suffix, eol = parsed
            stripped_value = strip_yaml_properties(old_value)
            if is_block_scalar_value(old_value) or has_indented_continuation(
                lines,
                idx,
                end,
                allow_indented_hash=stripped_value.startswith(('"', "'")),
            ):
                print(
                    f"Error: cannot update multiline or block scalar '{key}:' field in {path}",
                    file=sys.stderr,
                )
                return 1
            lines[idx] = format_front_matter_line(key, sep, new_value, suffix, eol)
            if key == "status":
                found_status = True
            else:
                found_done = True
            break

    fm_eol = "\r\n" if lines[start].endswith("\r\n") else "\n"
    insert_at = end
    if not found_status:
        lines.insert(insert_at, f"status: {status}{fm_eol}")
        insert_at += 1
    if not found_done:
        lines.insert(insert_at, f"done: {done_value}{fm_eol}")

    new_text = "".join(lines)
    if not validate_updated_task_text(
        original_lines,
        bounds,
        original_front_matter,
        new_text,
        status=status,
        expected_done=expected_done,
    ):
        print(
            f"Error: refusing to update {path}: update would alter unrelated content or produce invalid YAML",
            file=sys.stderr,
        )
        return 1

    with path.open("w", encoding="utf-8", newline="") as handle:
        handle.write(new_text)
    return 0


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="List or update agent task statuses in agent-tasks/*.md.")
    parser.add_argument("--repo", default=None, help="Path to repository root (defaults to git toplevel).")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--json", action="store_true", dest="as_json", help="Emit tasks and counts as JSON.")
    mode.add_argument("--set", nargs=2, metavar=("SLUG", "STATUS"), help="Set status for agent-tasks/<SLUG>.md.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    repo = find_repo_root(args.repo)
    if args.set is not None:
        slug, status = args.set
        return set_task_status(repo, slug, status)

    tasks = load_tasks(repo)
    counts = compute_counts(tasks)
    if args.as_json:
        print(json.dumps({"tasks": tasks, "counts": counts}, indent=2))
    else:
        sys.stdout.write(format_table(tasks, counts))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
