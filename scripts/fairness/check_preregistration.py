#!/usr/bin/env python3
"""Check that the first result for each experiment strictly follows registration."""

import argparse
import subprocess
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
        "--diff-filter=A",
        "--format=%H %cs",
        "--",
        path,
    )
    if not history:
        return None
    commit, date = history.splitlines()[0].split()
    return commit, date


def check_experiment(directory: Path, repo: Path, ref: str = "HEAD") -> tuple[str | None, str | None]:
    """Return registration date and any violation. Directory can be a snapshot of ref."""
    base = directory.parent.parent
    plan = base / "docs/preregistration" / f"{directory.name}.md"
    results = sorted((directory / "results").glob("*.json"))
    if not results and not plan.is_file():
        return None, None
    registration = None
    relative = plan.relative_to(base).as_posix()
    if plan.is_file() and exists(repo, f"{ref}:{relative}"):
        registration = first_add(repo, ref, relative)
    if not registration:
        return None, "Results exist but pre-registration is missing or uncommitted" if results else None
    registered, date = registration
    for result in results:
        added = first_add(repo, ref, result.relative_to(base).as_posix())
        if not added:
            continue  # Working-tree result after a committed registration.
        commit, _ = added
        if (
            registered == commit
            or subprocess.run(["git", "-C", repo, "merge-base", "--is-ancestor", registered, commit]).returncode
        ):
            return date, f"{result.name} ({commit[:10]}) does not strictly follow pre-registration ({registered[:10]})"
    return date, None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("experiments", type=Path)
    experiments = parser.parse_args().experiments.resolve()
    failed = False
    for directory in sorted(experiments.glob("*/")):
        _, reason = check_experiment(directory, experiments.parent)
        if reason:
            print(f"{directory.name}: {reason}")
            failed = True
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
