#!/usr/bin/env python3
"""Build a standalone dashboard from local inputs and optional GitHub metadata."""

import argparse
import importlib.util
import json
import math
import os
import posixpath
import re
import statistics
import subprocess
import sys
import tempfile
import tomllib
from collections import Counter, defaultdict
from dataclasses import asdict
from datetime import UTC, datetime
from decimal import Decimal
from html import escape
from pathlib import Path
from typing import Callable
from urllib.parse import quote

import yaml

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.dashboard import drift
from scripts.fairness.check_preregistration import check_experiment, check_experiments, exists, git


def read_yaml(path: Path, default=None):
    if not path.is_file():
        return default
    return yaml.safe_load(path.read_text()) or default


def timestamp(seconds: float) -> str:
    return datetime.fromtimestamp(seconds, UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def last_commit(repo: Path, path: str) -> int:
    return int(git(repo, "log", "-1", "--format=%ct", "--", path) or 0) if exists(repo, "HEAD") else 0


def github(repo: Path, args: argparse.Namespace) -> dict:
    if args.no_github:
        return {"error": "GitHub unavailable (disabled)"}
    if args.github_json:
        return json.loads(args.github_json.read_text())

    def gh(*command: str) -> list:
        return json.loads(subprocess.check_output(["gh", *command], cwd=repo, timeout=45, stderr=subprocess.PIPE))

    try:
        prs = gh(
            "pr",
            "list",
            "--state",
            "all",
            "--limit",
            "200",
            "--json",
            "number,title,headRefName,headRefOid,baseRefName,state,labels,files,"
            "createdAt,mergedAt,mergeCommit,closedAt,url",
        )
        runs = gh(
            "run",
            "list",
            "--branch",
            "main",
            "--limit",
            "20",
            "--json",
            "databaseId,workflowName,status,conclusion,createdAt,updatedAt,url",
        )
        return {"prs": prs, "runs": runs}
    except (OSError, subprocess.SubprocessError, ValueError):
        return {"error": "GitHub unavailable (gh failed)"}


def can_fetch(repo: Path, fixture: bool) -> bool:
    """Fixtures may only fetch from a planted local origin."""
    if not fixture:
        return True
    if "origin" not in git(repo, "remote").splitlines():
        return False
    return (repo / git(repo, "remote", "get-url", "origin")).is_dir()


def base_ref(repo: Path, base: str, fetch: bool, fixture: bool) -> str | None:
    remote = f"refs/remotes/origin/{base}"
    local = f"refs/heads/{base}"
    # Offline fixtures without an origin supply their own refs. A configured
    # origin must refresh successfully, even when a tracking ref already exists.
    if fetch and (not fixture or "origin" in git(repo, "remote").splitlines()):
        if not can_fetch(repo, fixture):
            return None
        try:
            git(repo, "fetch", "origin", f"+{local}:{remote}")
            return remote
        except subprocess.CalledProcessError:
            return None
    if exists(repo, remote):
        return remote
    return local if exists(repo, local) else None


def prepare_pr(repo: Path, pr: dict, fixture: bool = False) -> dict:
    head = pr["headRefName"]
    match = re.fullmatch(r"[^/]+/([\w.-]+)", head)
    spec = f"agent-tasks/{match[1]}.md" if match else None
    base = pr.get("baseRefName", "main")
    paths = [file["path"] for file in pr.get("files", [])]
    plans = {path for path in paths if path.startswith("docs/preregistration/") and path.endswith(".md")}
    ref = base_ref(repo, base, pr["state"] == "OPEN" and bool(plans), fixture)
    before = ref
    if pr["state"] == "MERGED":
        merge = (pr.get("mergeCommit") or {}).get("oid")
        before = f"{merge}^1" if merge else None
    # An unrelated HEAD can help locate a task spec, but cannot establish that a plan is new.
    history_unavailable = bool(plans) and not (before and exists(repo, f"{before}^{{commit}}"))
    existing = {path for path in plans if history_unavailable or exists(repo, f"{before}:{path}")}
    labels = [label["name"] if isinstance(label, dict) else label for label in pr.get("labels", [])]
    return {
        **pr,
        "url": pr.get("url", ""),
        "labels": labels,
        "paths": paths,
        "existing": existing,
        "history_unavailable": history_unavailable,
        "spec": spec,
        "has_spec": bool(spec and (spec in paths or exists(repo, f"{ref or 'HEAD'}:{spec}"))),
    }


def tasks(repo: Path, prs: list, now: float, update: bool) -> list[dict]:
    merged = {pr["spec"]: pr["mergedAt"][:10] for pr in prs if pr["state"] == "MERGED" and pr.get("mergedAt")}
    rows = []
    for path in sorted((repo / "agent-tasks").glob("*.md")):
        relative = path.relative_to(repo).as_posix()
        text = path.read_text()
        parts = re.split(r"(?m)^---[ \t]*$", text, maxsplit=2)
        if len(parts) != 3:
            continue
        task = yaml.safe_load(parts[1])
        if update and relative in merged and task["status"] != "done":
            header = parts[1]
            for key, value in (("status", "done"), ("done", merged[relative])):
                header, count = re.subn(rf"(?m)^{key}:[ \t]*[^#\n]*?(?=[ \t]*(?:#|$))", f"{key}: {value}", header)
                if not count:
                    header += f"{key}: {value}\n"
                task[key] = value
            path.write_text(text.replace(parts[1], header, 1))
        committed = last_commit(repo, relative)
        rows.append({**task, "path": relative, "age": now - committed if committed else 0})
    return rows


# Include-aware config loader from scripts/fairness/check_group.py (T2), once it exists.
LOAD_CONFIG: Callable | None = None


def group_checker(repo: Path) -> Callable | None:
    global LOAD_CONFIG
    path = repo / "scripts/fairness/check_group.py"
    if not path.is_file():
        return None
    spec = importlib.util.spec_from_file_location("check_group", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    LOAD_CONFIG = getattr(module, "load_config", None)
    return module.check_group


def checked_path(root: Path, path: Path) -> Path:
    if not path.resolve().is_relative_to(root):
        raise ValueError(f"Outside repository: {path}")
    return path


def normalized_name(name: str) -> str:
    if not isinstance(name, str):
        raise ValueError("Expected a path string")
    return posixpath.normpath(name.replace("\\", "/"))


def group_config(path: Path) -> dict:
    if not path.is_file():
        return {}
    config = yaml.safe_load(path.read_text())
    if not isinstance(config, dict):
        raise ValueError(f"{path.parent.name}/group.yaml must be a mapping")
    for key in ("arms", "seeds"):
        if not isinstance(config.get(key, []), list):
            raise ValueError(f"{path.parent.name}/group.yaml expects a list for {key}")
    for arm in config.get("arms", []):
        if not isinstance(arm, dict) or not isinstance(arm.get("name"), str):
            raise ValueError(f"{path.parent.name}/group.yaml expects named arms")
    return config


def arm_config(root: Path, directory: Path, arm: dict) -> dict | None:
    if not arm.get("config"):
        return None
    config = checked_path(root, directory / normalized_name(arm["config"]))
    if not config.is_file():
        return None
    if LOAD_CONFIG is not None:
        try:
            settings = LOAD_CONFIG(config)[0]  # includes resolved, as check_group.py sees the config
        except Exception:  # noqa: BLE001 - an unresolvable include is reported as a missing config
            return None
    else:
        settings = tomllib.loads(config.read_text()) if config.suffix == ".toml" else read_yaml(config, {})
    if not isinstance(settings, dict) or any(not isinstance(settings.get(k, {}), dict) for k in ("data", "selection")):
        raise ValueError(f"Expected mappings for {arm['config']} and its data and selection sections")
    return settings


def training_configs(root: Path) -> dict[str, dict]:
    configs = {}
    for path in sorted(root.glob("training/*.toml")):
        settings = tomllib.loads(checked_path(root, path).read_text())
        if not isinstance(settings.get("data", {}), dict):
            raise ValueError(f"Expected a mapping for data in {path.name}")
        configs[path.relative_to(root).as_posix()] = settings
    return configs


def training_paths(settings: dict) -> list[str]:
    try:
        sources = settings.get("orchestrator", {}).get("train", {}).get("source", [])
        if not isinstance(sources, list):
            raise ValueError("Expected a list for orchestrator.train.source")
        paths = []
        for source in sources:
            taskset = source.get("env", {}).get("taskset", {})
            # StaticFactsConfig defaults to the held-out 2048 tasks.
            path = taskset.get("tasks_path", "tasks/tasks.jsonl")
            if not isinstance(path, str):
                raise ValueError("Expected a string for tasks_path")
            paths.append(path)
        return paths
    except AttributeError as exc:
        raise ValueError("Expected mappings in training source configuration") from exc


def data_state(root: Path, settings: dict) -> dict:
    data = settings.get("data", {})
    manifest = data.get("manifest")
    log = data.get("decontamination_log")
    entries = training_paths(settings)
    manifest_path = checked_path(root, root / normalized_name(manifest)) if manifest else None
    if manifest_path and manifest_path.is_file():
        lines = manifest_path.read_text().splitlines()
        entries.extend(entry for line in lines if (entry := line.partition("#")[0].strip()))
    return {
        "manifest": manifest,
        "missing": bool(manifest_path and not manifest_path.is_file()),
        "entries": entries,
        "decontamination_log": log,
        "logged": bool(log and checked_path(root, root / normalized_name(log)).is_file()),
    }


def collect_inputs(root: Path, groups: list, link: str = "") -> list[dict]:
    inputs = [
        {"subject": f"{group['id']} / {arm['name']}", "link": group["link"], **arm["data"]}
        for group in groups
        for arm in group["arms"]
    ]
    for path, settings in training_configs(root).items():
        inputs.append({"subject": path, "link": link or path, **data_state(root, settings)})
    return inputs


def arm_state(root: Path, settings: dict, arm: dict, seeds: list, files: dict) -> dict:
    metrics = defaultdict(list)
    for seed in seeds:
        result = files.get(str(seed), {})
        for key, value in result.get("metrics", {}).items():
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                metrics[key].append(value)
    return {
        "name": arm["name"],
        "split": settings.get("selection", {}).get("split", ""),
        "data": data_state(root, settings),
        "metrics": dict(metrics),
        "complete": all(str(seed) in files for seed in seeds),
        "done": sum(str(seed) in files for seed in seeds),
    }


def collect_groups(root: Path, repo: Path, checker: Callable | None, ref: str = "HEAD", link: str = "") -> list:
    groups = []
    for directory, date, violation in check_experiments(root / "experiments", repo, ref):
        path = directory / "group.yaml"
        errors = [violation] if violation else []
        config = group_config(path)
        files = defaultdict(dict)
        splits = set()
        seeds = config.get("seeds", [])
        declared_seeds = {str(seed) for seed in seeds}
        declared_arms = {arm["name"] for arm in config.get("arms", [])}
        unexpected_results = []
        for file in sorted((directory / "results").glob("*.json")):
            result = json.loads(file.read_text())
            if (
                not isinstance(result, dict)
                or not isinstance(result.get("metrics", {}), dict)
                or not isinstance(result.get("split"), (str, type(None)))
            ):
                raise ValueError(f"malformed result {file.name}")
            splits.add(result.get("split"))
            arm_name, marker, seed = file.stem.rpartition("-seed")
            if not marker or arm_name not in declared_arms or seed not in declared_seeds:
                unexpected_results.append(file.name)
            if marker:
                files[arm_name][seed] = result
        arms = []
        missing_configs = []
        for arm in config.get("arms", []):
            settings = arm_config(root, directory, arm)
            if settings is None:
                missing_configs.append(f"Missing config for {arm['name']}: {arm.get('config') or 'no path'}")
            arms.append(arm_state(root, settings or {}, arm, seeds, files[arm["name"]]))
        if missing_configs:
            errors.extend(missing_configs)
        elif checker and path.is_file():
            try:
                errors.extend(checker(path))
            except Exception as exc:
                errors.append(f"Group check failed: {exc}")
        groups.append(
            {
                "id": directory.name,
                "link": link or f"experiments/{directory.name}/",
                "arms": arms,
                "seeds": seeds,
                "splits": splits,
                "unexpected_results": unexpected_results,
                "gate": config.get("gate"),
                "registered": date,
                "errors": errors,
                "counts": {a["name"]: len(files[a["name"]]) for a in arms},
            }
        )
    return groups


def snapshot(repo: Path, ref: str, dest: Path) -> None:
    """Materialize the full input tree so unchanged arms are compared with changed ones."""
    policies = {"configs/protected_data.yaml", "configs/fairness_policy.yaml"}

    # The group checker reads policies relative to its input tree.
    for policy in policies:
        if (repo / policy).is_file():
            (dest / policy).parent.mkdir(parents=True, exist_ok=True)
            (dest / policy).write_bytes((repo / policy).read_bytes())

    def copy(path: str) -> None:
        if path in policies:
            return
        target = checked_path(dest, dest / path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(subprocess.check_output(["git", "-C", repo, "show", f"{ref}:{path}"]))

    files = git(
        repo,
        "ls-tree",
        "-r",
        "--name-only",
        "-z",
        ref,
        "--",
        "experiments",
        "configs",
        "training",
        "docs/preregistration",
        "pyproject.toml",
    )
    for path in filter(None, files.split("\0")):
        if path.endswith((".yaml", ".yml", ".toml", ".json", ".md")):
            copy(path)
    configs = list(training_configs(dest).values())
    for group in dest.glob("experiments/*/group.yaml"):
        for arm in group_config(group).get("arms", []):
            configs.append(arm_config(dest, group.parent, arm) or {})
    for config in configs:
        data = config.get("data", {})
        for key in ("manifest", "decontamination_log"):
            if data.get(key):
                name = normalized_name(data[key])
                if exists(repo, f"{ref}:{name}"):
                    copy(name)


def pr_checks(
    repo: Path, pr: dict, checker: Callable | None, fixture: bool, data_paths: set[str]
) -> list[drift.DriftItem]:
    head = pr["headRefName"]
    if pr["state"] != "OPEN" or not any(
        p.startswith(("experiments/", "configs/", "training/", "docs/preregistration/")) or p in data_paths
        for p in pr["paths"]
    ):
        return []
    try:
        number = int(pr["number"])
        ref = f"refs/remotes/origin/pr/{number}"
        if can_fetch(repo, fixture):
            git(repo, "fetch", "origin", f"+refs/pull/{number}/head:{ref}")
        commit = git(repo, "rev-parse", "--verify", f"{ref}^{{commit}}")
        if commit != pr["headRefOid"]:
            raise ValueError(f"PR #{number} head mismatch: expected {pr['headRefOid']}, fetched {commit}")
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            snapshot(repo, commit, root)
            groups = collect_groups(root, repo, checker, commit, pr["url"])
            state = {"groups": groups, "checker": True, "protected_data": protected_data(repo)}
            state["inputs"] = collect_inputs(root, groups, pr["url"])
            return drift.fairness(state) + drift.data(state)
    except (OSError, ValueError, KeyError, subprocess.SubprocessError, yaml.YAMLError) as exc:
        return [drift.DriftItem("availability", "amber", head, pr["url"], f"PR checks unavailable: {exc}")]


def protected_data(root: Path) -> list[str]:
    config = read_yaml(root / "configs/protected_data.yaml", {})
    return config.get("benchmark_test", []) + config.get("evaluation_projects", [])


def experiments(state: dict, repo: Path) -> list:
    planned = {row["id"]: row for row in state["plan"].get("experiments", [])}
    groups = {g["id"]: g for g in state["groups"]}
    for path in repo.glob("docs/preregistration/E*.md"):
        if path.stem not in groups:
            date, _ = check_experiment(repo / "experiments" / path.stem, repo, additions={})
            groups[path.stem] = {"registered": date, "arms": [], "seeds": []}
    rows = []
    for eid in dict.fromkeys([*planned, *groups]):
        group = groups.get(eid, {"arms": [], "seeds": []})
        delta = drift.gate_delta(group)
        gate = group.get("gate")
        verdict = "pending" if gate else None
        if delta is not None:
            verdict = "pass" if delta > Decimal(str(gate["min_delta"])) else "fail"
        arms = []
        for arm in group["arms"]:
            scores = {}
            for key, values in arm["metrics"].items():
                n = len(values)
                scores[key] = {
                    "mean": statistics.mean(values),
                    "n": n,
                    "ci95": 1.96 * statistics.stdev(values) / math.sqrt(n) if n > 1 else None,
                }
            arms.append({"name": arm["name"], "done": arm["done"], "scores": scores})
        rows.append(
            {
                **planned.get(eid, {}),
                "id": eid,
                "registered": group.get("registered"),
                "arms": arms,
                "seeds": group["seeds"],
                "done": sum(a["done"] for a in arms),
                "gate": verdict,
            }
        )
    return rows


def people_and_events(repo: Path, tasks: list, prs: list) -> tuple[dict, list]:
    agents = defaultdict(lambda: {"tasks": Counter(), "reviews": 0, "raised": 0, "received": 0})
    for task in tasks:
        agents[task["agent"]]["tasks"][task["status"]] += 1
    events = []
    if exists(repo, "HEAD"):
        for line in git(repo, "log", "-30", "--format=%ct%x09%h %s").splitlines():
            seconds, title = line.split("\t", 1)
            events.append({"date": timestamp(int(seconds)), "type": "commit", "title": title})
    for pr in prs:
        date = pr.get("mergedAt") or pr.get("closedAt") or pr.get("createdAt")
        if date:
            events.append(
                {
                    "date": date,
                    "type": pr["state"].lower(),
                    "title": pr.get("title", pr["headRefName"]),
                    "link": pr["url"],
                }
            )
    for path in repo.glob("reviews/*/*.md"):
        if path.name.endswith((".prompt.md", ".prev.md")):
            continue
        branch = path.parent.name.replace("__", "/")
        author = branch.partition("/")[0]
        text = path.read_text()
        verdict = re.search(r"VERDICT:\s*(APPROVE|REQUEST_CHANGES)", re.sub(r"\*+|_{2,}", "", text))
        blockers = sum(bool(re.search(r"\bblocker\b", line, re.I)) for line in text.splitlines())
        agents[path.stem]["reviews"] += 1
        agents[path.stem]["raised"] += blockers
        agents[author]["received"] += blockers
        relative = path.relative_to(repo).as_posix()
        events.append(
            {
                "date": timestamp(last_commit(repo, relative) or path.stat().st_mtime),
                "type": "review",
                "title": f"{path.stem} · {branch} · {verdict[1] if verdict else 'No verdict'}",
                "link": relative,
            }
        )
    return dict(agents), sorted(events, key=lambda event: event["date"], reverse=True)[:30]


def narrative(repo: Path, events: list, runs: list) -> dict:
    path = repo / "docs/status/STATUS.md"
    if not path.is_file():
        return {"text": "No narrative yet.", "stale": True}
    inputs = [
        "agent-tasks/*.md",
        "reviews/*/*.md",
        "experiments/**/*",
        "configs/**/*",
        "docs/plan_index.yaml",
        "docs/reproductions.yaml",
        "docs/preregistration/*.md",
    ]
    latest = max((p.stat().st_mtime for pattern in inputs for p in repo.glob(pattern) if p.is_file()), default=0)
    for event in [*events, *runs]:
        when = event.get("date") or event.get("updatedAt") or event.get("createdAt")
        if when:
            latest = max(latest, datetime.fromisoformat(when).timestamp())
    modified = max(last_commit(repo, "docs/status/STATUS.md"), path.stat().st_mtime)
    return {"text": path.read_text(), "stale": modified < latest}


def collect(repo: Path, args: argparse.Namespace) -> dict:
    now = datetime.now(UTC).timestamp()
    plan = read_yaml(repo / "docs/plan_index.yaml", {})
    remote = github(repo, args)
    fixture = bool(args.github_json)
    prs = [prepare_pr(repo, pr, fixture) for pr in remote.get("prs", [])]
    work = tasks(repo, prs, now, not args.no_write_status)
    checker = group_checker(repo)
    records = {r["target"]: r for r in read_yaml(repo / "docs/reproductions.yaml", [])}
    reproductions = [drift.summarize(t, records.get(t["id"], {})) for t in plan.get("reproduction_targets", [])]
    groups = collect_groups(repo, repo, checker)
    state = {
        "plan": plan,
        "tasks": work,
        "prs": prs,
        "checker": bool(checker),
        "reproductions": reproductions,
        "protected_data": protected_data(repo),
        "groups": groups,
        "inputs": collect_inputs(repo, groups),
    }
    rules = [drift.results, drift.fairness, drift.data, drift.protocol, drift.reproduction, drift.scope, drift.schedule]
    items = [item for rule in rules for item in rule(state)]
    data_paths = {
        normalized_name(source[key])
        for source in state["inputs"]
        for key in ("manifest", "decontamination_log")
        if source[key]
    }
    for pr in prs:
        items.extend(pr_checks(repo, pr, checker, fixture, data_paths))
    items.sort(key=lambda i: ["red", "amber", "info"].index(i.severity))
    agents, events = people_and_events(repo, work, prs)
    milestone = next((m for m in plan.get("milestones", []) if m["id"] == plan["current_milestone"]), {})
    runs = remote.get("runs", [])
    overview = {
        "milestone": milestone,
        "checks": plan.get("checks", []),
        "tasks_total": len(work),
        "tasks_done": sum(t["status"] == "done" for t in work),
        "updated": timestamp(now),
        "github": remote.get("error", "GitHub available"),
        "runs": runs,
        "open_prs": sum(pr["state"] == "OPEN" for pr in prs),
    }
    return {
        "overview": overview,
        "experiments": experiments(state, repo),
        "reproductions": reproductions,
        "drift": [asdict(item) for item in items],
        "agents": agents,
        "activity": events,
        "narrative": narrative(repo, events, runs),
    }


STYLE = """
*{box-sizing:border-box}
body{margin:0;background:#f3f5f4;color:#163532;font:15px/1.5 system-ui,sans-serif}
header{background:#103733;color:white;border-top:5px solid #78d5aa}
main,.wrap{width:min(1220px,94%);margin:auto}
.wrap{padding:24px 0}
h1,h2,p{margin:0}
h1{font-size:clamp(26px,4vw,40px);letter-spacing:-.04em}
h2{font-size:21px;letter-spacing:-.03em}
nav,.summary,.checks,.line{display:flex;gap:14px;flex-wrap:wrap;align-items:center}
.line{justify-content:space-between}
nav{margin:18px 0;gap:20px}
a{color:#106855;text-underline-offset:3px}
nav a{text-decoration:none;font-weight:600}
a:hover{text-decoration:underline}
section,.card{background:white;border:1px solid #d6e0dd;border-radius:12px;padding:20px;margin-bottom:18px}
.summary{align-items:stretch}
.card{flex:1;min-width:170px;margin-bottom:0}
.card:first-child{flex:2}
.big{font-size:24px;letter-spacing:-.03em;display:block;margin:4px 0}
small,th{font-size:12px;color:#516c67}
th,.eyebrow{text-transform:uppercase;letter-spacing:.08em;font-weight:650}
.eyebrow{font-size:12px;color:#98e6c6}
.checks{margin:16px 0 24px;gap:10px}
.checks div{flex:1;min-width:160px;font-size:13px}
.badge{font:600 12px/1.5 system-ui;display:inline-block;border-radius:5px;background:#edf1f2;color:#435962;padding:2px 7px}
.red,.fail{color:#9e3030;background:#fce5e2}
.amber,.partial{color:#844600;background:#fff0cf}
.done,.pass,.core{color:#116246;background:#dff5e9}
.scroll{overflow:auto;max-height:34rem;margin-top:12px}
table{width:100%;border-spacing:0;text-align:left;font-size:14px;font-variant-numeric:tabular-nums}
th{background:#f4f7f6;position:sticky;top:0}
td,th{padding:10px 12px;border-bottom:1px solid #e1e9e6;vertical-align:top}
td:first-child{white-space:nowrap}td{overflow-wrap:anywhere;min-width:72px}
tr:hover td{background:#f8faf9}
pre{white-space:pre-wrap;overflow-wrap:anywhere;font-size:14px}
svg{display:block;width:100%;height:7px;margin-top:12px}
@media(max-width:700px){section,.card{padding:12px}table{min-width:640px}nav{gap:10px}}
"""


def esc(value: object) -> str:
    return escape(str(value)) if value is not None else "—"


def number(value: float | None) -> str:
    return "—" if value is None else f"{value:.4g}"


def badge(value: str | None) -> str:
    return f'<span class="badge {esc(value)}">{esc(value)}</span>' if value else "—"


def table(headings: str, rows: list) -> str:
    if not rows:
        return "<p>None recorded.</p>"
    header = "".join(f"<th>{h}</th>" for h in headings.split("|"))
    body = "".join("<tr>" + "".join(f"<td>{cell}</td>" for cell in row) + "</tr>" for row in rows)
    return f'<div class="scroll"><table><thead><tr>{header}</tr></thead><tbody>{body}</tbody></table></div>'


def arm_scores(arms: list) -> str:
    lines = []
    for arm in arms:
        for metric, score in arm["scores"].items():
            ci = number(score["ci95"]) if score["ci95"] is not None else "unavailable"
            lines.append(f"{esc(arm['name'])} · {esc(metric)} {number(score['mean'])} ± {ci}")
    return "<br>".join(lines) or "—"


def render(data: dict, repo: Path, out: Path) -> str:
    def link(path: str | None, title: str) -> str:
        if not path:
            return esc(title)
        href = path if path.startswith(("https://", "http://")) else quote(os.path.relpath(repo / path, out))
        return f'<a href="{esc(href)}">{esc(title)}</a>'

    overview = data["overview"]
    milestone = overview["milestone"]
    items = data["drift"]
    levels = Counter(i["severity"] for i in items)
    done, total = overview["tasks_done"], overview["tasks_total"]
    checks = "".join(
        f"<div><b>{esc(c['id'])}</b> {badge(c['status'])}<br>{esc(c['title'])}</div>" for c in overview["checks"]
    )
    runs = overview["runs"]
    ci = "No main runs"
    if runs:
        ci = link(runs[0].get("url"), runs[0].get("conclusion") or runs[0].get("status", "pending"))
    remote = (
        f"{overview['open_prs']} open PRs · Main CI {ci}"
        if overview["github"] == "GitHub available"
        else "PR and CI checks unavailable"
    )
    summary = f"""
    <div class="summary" id="overview">
      <div class="card"><small>Current milestone</small>
        <b class="big">{esc(milestone.get("id"))} · {esc(milestone.get("title"))}</b>
        {esc(milestone.get("gate") or milestone.get("note"))}</div>
      <div class="card"><small>Tasks complete</small><b class="big">{done} / {total}</b>
        <svg viewBox="0 0 100 2" preserveAspectRatio="none" aria-hidden="true">
        <rect width="100" height="2" fill="#e1e9e6"/>
        <rect width="{100 * done / max(1, total)}" height="2" fill="#178664"/></svg></div>
      <div class="card"><small>Drift</small><b class="big">{levels["red"]} red · {levels["amber"]} amber</b>
        {levels["info"]} informational</div>
      <div class="card"><small>Repository</small><br><b>{esc(overview["github"])}</b><br>{remote}</div>
    </div><div class="checks">{checks}</div>"""
    panels = {}
    panels["Fairness and drift"] = table(
        "Severity|Rule|Subject|Reason",
        [(badge(i["severity"]), esc(i["type"]), link(i["link"], i["subject"]), esc(i["reason"])) for i in items],
    )
    panels["Experiments"] = (
        "<small>Approximate 95% normal intervals across seeds. One seed gives no interval. "
        "These summaries do not estimate paired differences over benchmark items.</small>"
        + table(
            "ID|Question and primary metric|Pre-registered|Runs / arms × seeds|Mean ± 95% CI|Gate",
            [
                (
                    f"{esc(e['id'])}<br>{badge(e.get('tag'))}",
                    f"{esc(e.get('question'))}<br><small>{esc(e.get('primary_metric'))}</small>",
                    link(f"docs/preregistration/{e['id']}.md", f"Yes · {e['registered']}") if e["registered"] else "No",
                    f"{e['done']} / {len(e['arms'])} × {len(e['seeds'])}" if e["arms"] else "—",
                    arm_scores(e["arms"]),
                    badge(e["gate"]),
                )
                for e in data["experiments"]
            ],
        )
    )
    panels["Reproductions"] = table(
        "Benchmark|Model|Metric|Published|Mean|Std|n|Tolerance|Explanation",
        [
            (
                esc(r["benchmark"]),
                esc(r["model"]),
                esc(r["metric"]),
                number(r["published"]),
                number(r["mean"]),
                number(r["std"]),
                r["n"],
                badge({True: "pass", False: "fail", None: "pending"}[r["passed"]]),
                link(r["explanation"], "Read") if r.get("explanation") else "—",
            )
            for r in data["reproductions"]
        ],
    )
    panels["Agents"] = table(
        "Agent|Tasks by status|Reviews given|Blockers raised|Blockers received",
        [
            (
                esc(name),
                " · ".join(f"{n} {esc(k)}" for k, n in agent["tasks"].items()) or "—",
                agent["reviews"],
                agent["raised"],
                agent["received"],
            )
            for name, agent in sorted(data["agents"].items())
        ],
    )
    panels["Activity"] = table(
        "UTC|Event|Details",
        [
            (esc(e["date"][:16].replace("T", " ")), esc(e["type"]), link(e.get("link"), e["title"]))
            for e in data["activity"]
        ],
    )
    story = data["narrative"]
    panels["Narrative"] = (badge("stale") if story["stale"] else "") + f"<pre>{esc(story['text'])}</pre>"
    nav = "".join(f'<a href="#{name.split()[0]}">{name}</a>' for name in panels)
    sections = "".join(
        f'<section id="{name.split()[0]}"><h2>{name}</h2>{body}</section>' for name, body in panels.items()
    )
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>Fixpoint · Research dashboard</title><style>{STYLE}</style></head>
<body><header><div class="wrap"><div class="eyebrow">Fixpoint / Research dashboard</div>
<div class="line"><h1>Research overview</h1><span>Updated {overview["updated"]}</span></div></div></header>
<main><nav><a href="#overview">Overview</a>{nav}</nav>{summary}{sections}</main></body></html>"""


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path)
    parser.add_argument("--out", type=Path)
    remote = parser.add_mutually_exclusive_group()
    remote.add_argument("--github-json", type=Path)
    remote.add_argument("--no-github", action="store_true")
    parser.add_argument("--no-write-status", action="store_true")
    args = parser.parse_args()
    repo = (args.repo or Path(git(Path.cwd(), "rev-parse", "--show-toplevel"))).resolve()
    out = args.out or repo / "dashboard"
    data = collect(repo, args)
    html = render(data, repo, out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "data.json").write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    (out / "index.html").write_text(html)


if __name__ == "__main__":
    main()
