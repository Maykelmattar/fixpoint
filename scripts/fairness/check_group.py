#!/usr/bin/env python3
"""Check experiment arms for unmatched settings, test-set selection and protected training data."""

import argparse
import fnmatch
import posixpath
import re
import sys
import tomllib
from copy import deepcopy
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path
from typing import Any

import yaml

type Config = dict[str, Any]
LIST_INDEX = re.compile(r"\[\d+\]")
MISSING = object()
INPUT_ERRORS = (OSError, ValueError, yaml.YAMLError, KeyError, TypeError)


@dataclass
class Report:
    group_id: str
    problems: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def error(self, message: str) -> None:
        self.problems.append(f"{self.group_id}: {' '.join(message.splitlines())}")


def read_config(path: Path) -> Config:
    text = path.read_text(encoding="utf-8")
    if path.suffix == ".toml":
        return tomllib.loads(text)
    if path.suffix not in {".yaml", ".yml"}:
        raise ValueError(f"unsupported config format: {path}")
    config = yaml.safe_load(text)
    if not isinstance(config, dict):
        raise ValueError(f"expected a mapping in {path}")
    return config


def merge(base: Config, overrides: Config) -> Config:
    merged = deepcopy(base)
    for key, value in overrides.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            # A single deepcopy preserves YAML aliases, so replace the overridden branch.
            merged[key] = merge(base[key], value)
        else:
            merged[key] = deepcopy(value)
    return merged


def repo_root(path: Path) -> Path | None:
    return next((p for p in path.parents if (p / "pyproject.toml").is_file()), None)


def load_config(path: Path) -> tuple[Config, list[Path]]:
    """Return the merged config and resolved paths in merge order, includes first."""
    path = path.resolve()
    return _load_config(path, repo_root(path))


def _load_config(path: Path, root: Path | None, stack: tuple[Path, ...] = ()) -> tuple[Config, list[Path]]:
    path = path.resolve()
    if root and not path.is_relative_to(root):
        raise ValueError(f"config outside repository: {path}")
    if path in stack:
        raise ValueError("include cycle: " + " -> ".join(p.name for p in (*stack, path)))
    config = read_config(path)
    toml = path.suffix == ".toml"
    includes = config.pop("includes" if toml else "include", [])
    if not toml and isinstance(includes, str):
        includes = [includes]
    if not isinstance(includes, list) or not all(isinstance(item, str) for item in includes):
        raise ValueError(f"invalid includes in {path}")
    merged = {}
    files = []
    for include in includes:
        base, sources = _load_config(path.parent / include, root, (*stack, path))
        merged = merge(merged, base)
        files.extend(sources)
    merged = merge(merged, config)
    files.append(path)
    return merged, files


def flatten(config: Config) -> Config:
    flat = {}

    def visit(value: Any, name: str) -> None:
        if isinstance(value, dict) and value:
            for key, child in value.items():
                visit(child, f"{name}.{key}")
        elif isinstance(value, list) and value:
            for index, child in enumerate(value):
                visit(child, f"{name}[{index}]")
        elif name in flat:
            raise ValueError(f"ambiguous dotted key {name}")
        else:
            flat[name] = value

    for key, value in config.items():
        visit(value, str(key))
    return flat


def at_or_below(key: str, prefix: str) -> bool:
    if not key.startswith(prefix):
        return False
    return key == prefix or key[len(prefix)] == "." or LIST_INDEX.match(key, len(prefix)) is not None


def same_value(left: Any, right: Any) -> bool:
    """Compare config leaves and seed lists without equating booleans and integers."""
    if type(left) is not type(right):
        return False
    if isinstance(left, list):
        return len(left) == len(right) and all(same_value(a, b) for a, b in zip(left, right))
    if isinstance(left, dict):
        return left.keys() == right.keys() and all(same_value(value, right[key]) for key, value in left.items())
    return left == right


def budget_segments(root: Path) -> set[str]:
    path = root / "configs/fairness_policy.yaml"
    segments = read_config(path).get("budget_segments")
    if not isinstance(segments, list) or not segments or not all(isinstance(s, str) and s for s in segments):
        raise ValueError(f"expected budget_segments to be a nonempty list of nonempty strings in {path}")
    return {segment.lower() for segment in segments}


def compare(arms: dict[str, Config], allowed: list[str], budget: set[str], report: Report) -> None:
    def is_budget_key(key: str) -> bool:
        return any(segment in budget for segment in LIST_INDEX.sub("", key).lower().split("."))

    if not isinstance(allowed, list) or not all(isinstance(key, str) for key in allowed):
        raise ValueError("expected a list of allowed_differences")
    for entry in allowed:
        if is_budget_key(entry):
            report.error(f"allowed_differences cannot include budget key {entry}")

    for key in sorted({key for config in arms.values() for key in config}):
        covered = any(at_or_below(key, prefix) for prefix in allowed)
        if covered and not is_budget_key(key):
            continue
        values = {name: config.get(key, MISSING) for name, config in arms.items()}
        first = next(iter(values.values()))
        if any(not same_value(value, first) for value in values.values()):
            details = " ".join(f"{name}={'<missing>' if v is MISSING else repr(v)}" for name, v in values.items())
            reason = "arms differ outside allowed_differences"
            if covered:
                reason = "allowed_differences cannot override budget key"
            elif index := LIST_INDEX.search(key):
                reason += f" in list {key[:index.start()]}"
            report.error(f"{reason}: {key}: {details}")


@cache
def patterns(glob: str) -> tuple[str, ...]:
    """Allow ** to match zero directories, including the directory itself for trailing /**."""
    head, marker, tail = glob.partition("**/")
    if not marker:
        if glob.endswith("/**"):
            return (glob, glob.removesuffix("/**"))
        return (glob,)
    return tuple(head + part + rest for part in ("", marker) for rest in patterns(tail))


def check_manifest(root: Path, name: str, protected: Config, report: Report) -> None:
    path = (root / name).resolve()
    if not path.is_relative_to(root):
        report.error(f"manifest outside repository: {name}")
        return
    if not path.is_file():
        report.error(f"missing manifest {name}")
        return
    rules = []
    for category in ("benchmark_test", "evaluation_projects"):
        globs = protected.get(category)
        if not isinstance(globs, list) or not globs or not all(isinstance(glob, str) and glob for glob in globs):
            raise ValueError(f"expected {category} to be a nonempty list of nonempty strings in configs/protected_data.yaml")
        rules.extend((category, glob, patterns(glob.lower())) for glob in globs)
    with path.open(encoding="utf-8") as manifest:
        for number, line in enumerate(manifest, 1):
            entry = line.partition("#")[0].strip()
            if not entry:
                continue
            normalized = posixpath.normpath(entry.replace("\\", "/")).lower()
            for category, glob, variants in rules:
                if any(fnmatch.fnmatchcase(normalized, pattern) for pattern in variants):
                    report.error(f"manifest {name} line {number} '{entry}' matches {category} '{glob}'")
                    break


def check_seeds(group: Config, report: Report) -> None:
    overrides = group.get("arm_seeds", {})
    if not isinstance(overrides, dict) or not isinstance(group["seeds"], list):
        raise ValueError("expected seeds list and optional arm_seeds mapping")
    seeds = {}
    for arm in group["arms"]:
        name = arm["name"]
        if name in seeds:
            raise ValueError(f"duplicate arm {name}")
        seeds[name] = overrides.get(name, group["seeds"])
        if not isinstance(seeds[name], list):
            raise ValueError(f"expected seed list for {name}")
    if overrides.keys() - seeds.keys():
        report.error("arm_seeds contains unknown arms")
    first = next(iter(seeds.values()))
    if any(not same_value(value, first) for value in seeds.values()):
        report.error("different arm_seeds: " + " ".join(f"{name}={value}" for name, value in seeds.items()))


def check_arms(path: Path, group: Config, report: Report) -> None:
    if not isinstance(group["arms"], list) or not group["arms"]:
        raise ValueError("expected a nonempty list of arms")
    check_seeds(group, report)
    root = repo_root(path)
    if root is None:
        raise ValueError("cannot locate pyproject.toml for configs/fairness_policy.yaml")
    arms = {}
    manifests = set()
    for arm in group["arms"]:
        name = arm["name"]
        try:
            resolved, _ = _load_config(path.parent / arm["config"], root)
            config = flatten(resolved)
        except INPUT_ERRORS as exc:
            report.error(f"{name}: {exc}")
            continue
        arms[name] = config
        splits = [key for key in config if at_or_below(key, "selection.split")]
        if not splits:
            report.warnings.append(f"{report.group_id}: warning: {name} missing selection.split")
        for key in splits:
            if "test" in str(config[key]).lower():
                report.error(f"{name}: {key} contains test: {config[key]!r}")
        manifest_keys = [key for key in config if at_or_below(key, "data.manifest")]
        if manifest_keys:
            manifest = config.get("data.manifest")
            if manifest_keys != ["data.manifest"] or not isinstance(manifest, str) or not manifest:
                report.error(f"{name}: expected a path for data.manifest")
            else:
                manifests.add(manifest)

    compare(arms, group.get("allowed_differences", []), budget_segments(root), report)
    if manifests:
        protected = read_config(root / "configs/protected_data.yaml")
        for manifest in sorted(manifests):
            check_manifest(root, manifest, protected, report)


def inspect_group(path: Path) -> Report:
    report = Report(path.resolve().parent.name)
    try:
        group = read_config(path)
        report.group_id = group["id"]
        check_arms(path.resolve(), group, report)
    except INPUT_ERRORS as exc:
        report.error(f"{path}: {exc}")
    return report


def check_group(path: Path) -> list[str]:
    """Return failures for the dashboard, excluding advisory warnings."""
    return inspect_group(path).problems


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("group", type=Path, nargs="?")
    source.add_argument("--all", type=Path, metavar="DIR")
    args = parser.parse_args()
    paths = sorted(args.all.glob("*/group.yaml")) if args.all else [args.group]
    failed = False
    for path in paths:
        report = inspect_group(path)
        for warning in report.warnings:
            print(warning, file=sys.stderr)
        if report.problems:
            failed = True
            for problem in report.problems:
                print(problem)
        else:
            print(f"OK {report.group_id}")
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
