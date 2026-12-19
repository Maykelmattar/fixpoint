#!/usr/bin/env python3
"""Check that every result addition strictly follows experiment registration."""

import argparse
import subprocess
from collections.abc import Iterator
from pathlib import Path


def git(repo: Path, *args: str) -> str:
    return subprocess.check_output(["git", "-C", repo, *args], text=True).strip()


def exists(repo: Path, obj: str) -> bool:
    return subprocess.run(["git", "-C", repo, "cat-file", "-e", obj], stderr=subprocess.DEVNULL).returncode == 0


def first_add(repo: Path, ref: str, path: str) -> tuple[str, str] | None:
    history = git(
        repo,
        "log",
        ref,
        "--reverse",
        "--topo-order",
        "--full-history",
        "--diff-merges=separate",
        "--no-renames",
        "--diff-filter=A",
        "--format=%H %cs",
        "--",
        path,
    )
    if not history:
        return None
    commit, date = history.splitlines()[0].split()
    return commit, date


def result_history(repo: Path, ref: str = "HEAD") -> dict[str, dict[str, str]]:
    """Map each experiment's adding commits to one example path, including deleted results."""
    additions: dict[str, dict[str, str]] = {}
    if not exists(repo, ref):
        return additions
    log = git(
        repo,
        "log",
        ref,
        "--full-history",
        "--diff-merges=separate",
        "--no-renames",
        "--diff-filter=A",
        "--format=%H",
        "--name-only",
        "-z",
        "--",
        ":(glob)experiments/*/results/**",
    )
    # Hashes and paths are NUL-separated. Every matching path contains a slash.
    for field in filter(None, log.split("\0")):
        if "/" not in field:
            commit = field
        else:
            _, experiment, _, path = field.split("/", 3)
            additions.setdefault(experiment, {})[commit] = path
    return additions


def check_experiment(
    directory: Path, repo: Path, ref: str = "HEAD", additions: dict[str, str] | None = None
) -> tuple[str | None, str | None]:
    """Return registration date and any violation. Directory can be a snapshot of ref."""
    base = directory.parent.parent
    plan = base / "docs/preregistration" / f"{directory.name}.md"
    if additions is None:
        additions = result_history(repo, ref).get(directory.name, {})
    registration = None
    relative = plan.relative_to(base).as_posix()
    if plan.is_file() and exists(repo, f"{ref}:{relative}"):
        registration = first_add(repo, ref, relative)
    if not registration:
        results = additions or any(p.is_file() for p in (directory / "results").rglob("*"))
        return None, "Results exist but pre-registration is missing or uncommitted" if results else None
    registered, date = registration
    for commit, path in additions.items():
        if not exists(repo, f"{commit}^1:{relative}"):
            return date, f"{path} ({commit[:10]}) has no pre-registration in its parent commit"
        if (
            registered == commit
            or subprocess.run(["git", "-C", repo, "merge-base", "--is-ancestor", registered, commit]).returncode
        ):
            return date, f"{path} ({commit[:10]}) does not strictly follow pre-registration ({registered[:10]})"
    return date, None


def check_experiments(
    experiments: Path, repo: Path, ref: str = "HEAD"
) -> Iterator[tuple[Path, str | None, str | None]]:
    """Scan history once, including experiments whose entire directory was deleted."""
    history = result_history(repo, ref)
    for name in sorted({p.name for p in experiments.glob("*/")} | history.keys()):
        directory = experiments / name
        date, reason = check_experiment(directory, repo, ref, history.get(name, {}))
        yield directory, date, reason


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("experiments", type=Path)
    experiments = parser.parse_args().experiments.resolve()
    failed = False
    for directory, _, reason in check_experiments(experiments, experiments.parent):
        if reason:
            print(f"{directory.name}: {reason}")
            failed = True
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
