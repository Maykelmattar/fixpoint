"""Drift rules over collected snapshots. No filesystem, clock or network access."""

import fnmatch
import posixpath
import statistics
from dataclasses import dataclass
from decimal import Decimal
from functools import cache
from typing import Literal

type State = dict
type Severity = Literal["red", "amber", "info"]


@dataclass(frozen=True)
class DriftItem:
    type: str
    severity: Severity
    subject: str
    link: str
    reason: str


@cache
def patterns(glob: str) -> set[str]:
    """fnmatch treats ** like *, so also expand every optional directory prefix; a trailing /** also matches the bare directory."""
    before, marker, after = glob.partition("**/")
    if not marker:
        return {glob, glob[:-3]} if glob.endswith("/**") else {glob}
    return {before + part + tail for tail in patterns(after) for part in ("", marker)}


def matches(path: str, glob: str) -> bool:
    return any(fnmatch.fnmatchcase(path, pattern) for pattern in patterns(glob))


def fairness(state: State) -> list[DriftItem]:
    items = []
    if not state["checker"]:
        items.append(DriftItem("fairness", "info", "Group checks", "scripts/fairness/", "fairness checker not built"))
    for group in state["groups"]:
        issues = list(group["errors"])
        issues.extend(f"Undeclared arm or seed in {name}" for name in group["unexpected_results"])
        counts = group["counts"]
        if len(set(counts.values())) > 1:
            issues.append(f"Unequal result counts {counts}")
        if len(group["splits"]) > 1:
            issues.append(f"Inconsistent result splits: {', '.join(sorted(map(str, group['splits'])))}")
        for arm in group["arms"]:
            if "test" in str(arm["split"]).lower():
                issues.append(f"{arm['name']} selects on {arm['split']}")
        items.extend(DriftItem("fairness", "red", group["id"], group["link"], reason) for reason in issues)
    return items


def data(state: State) -> list[DriftItem]:
    items = []
    for source in state["inputs"]:
        if not source["manifest"] and not source["entries"]:
            continue
        subject, link = source["subject"], source["link"]
        if source["missing"]:
            items.append(DriftItem("data", "red", subject, link, f"Missing manifest {source['manifest']}"))
        if not source["logged"]:
            items.append(DriftItem("data", "red", subject, link, "Missing decontamination log"))
        for line in source["entries"]:
            normalized = posixpath.normpath(line.replace("\\", "/")).lower()
            for glob in state["protected_data"]:
                if matches(normalized, glob.lower()):
                    items.append(DriftItem("data", "red", subject, link, f"{line} matches {glob}"))
                    break
    return items


def protocol(state: State) -> list[DriftItem]:
    items = []
    for pr in state["prs"]:
        if pr["state"] != "OPEN" and (pr.get("mergedAt") or "") < "2026-12-18":
            continue
        if pr.get("history_unavailable"):
            items.append(
                DriftItem(
                    "availability",
                    "amber",
                    pr["headRefName"],
                    pr["url"],
                    "Pre-registration history unavailable. Treating all changed plans as existing.",
                )
            )
        if "human-approved" in pr["labels"]:
            continue
        for path in pr["paths"]:
            if path.startswith("docs/preregistration/") and path not in pr["existing"]:
                continue
            if any(matches(path, glob) for glob in state["plan"].get("protected_paths", [])):
                items.append(
                    DriftItem("protocol", "red", pr["headRefName"], pr["url"], f"{path} changed without human approval")
                )
    return items


def summarize(target: dict, record: dict) -> dict:
    values = [v for v in record.get("seeds", {}).values() if not isinstance(v, bool)]
    mean = statistics.mean(values) if values else None
    std = statistics.stdev(values) if len(values) > 1 else (0 if values else None)
    passed = None
    # PLAN's band is max(1, 2 sd) over three seeds; with fewer, the spread of one or two runs would only widen it.
    band = max(1.0, 2 * std) if len(values) >= 3 else 1.0
    if mean is not None and target["published"] is not None:
        passed = abs(mean - target["published"]) <= band
    return {**target, **record, "mean": mean, "std": std, "n": len(values), "band": band, "passed": passed}


def reproduction(state: State) -> list[DriftItem]:
    return [
        DriftItem(
            "reproduction",
            "red" if row.get("used_in_results") else "amber",
            row["id"],
            "docs/reproductions.yaml",
            f"Mean {row['mean']:.3g} outside tolerance ±{row['band']:.3g} of {row['published']}",
        )
        for row in state["reproductions"]
        if row["passed"] is False and not row.get("explanation")
    ]


def scope(state: State) -> list[DriftItem]:
    items = []
    for pr in state["prs"]:
        if pr["state"] == "OPEN" and pr["spec"] and not pr["has_spec"]:
            items.append(DriftItem("scope", "amber", pr["headRefName"], pr["url"], f"Missing {pr['spec']}"))
    for task in state["tasks"]:
        if not task.get("plan_sections"):
            items.append(DriftItem("scope", "amber", task["id"], task["path"], "No plan sections"))
    return items


def schedule(state: State) -> list[DriftItem]:
    items = []
    for task in state["tasks"]:
        if task["status"] == "blocked":
            items.append(
                DriftItem("schedule", "info", task["id"], task["path"], task.get("blocked_reason") or "Blocked")
            )
        elif task["status"] in ("in_progress", "in_review") and task["age"] > 7 * 86400:
            items.append(DriftItem("schedule", "amber", task["id"], task["path"], "No task commit in over 7 days"))
    return items


def gate_delta(group: dict) -> Decimal | None:
    gate = group.get("gate")
    if not gate or not group["seeds"] or len(group["splits"]) > 1 or group["unexpected_results"]:
        return None
    if not all(arm["complete"] for arm in group["arms"]):
        return None
    scores = {arm["name"]: arm["metrics"].get(gate["metric"], []) for arm in group["arms"]}
    left, right = scores.get(gate["arm"], []), scores.get(gate["baseline"], [])
    if len(left) != len(group["seeds"]) or len(right) != len(left):
        return None
    # Subtract before dividing so equality at a decimal threshold stays a failure.
    return statistics.mean(Decimal(str(a)) - Decimal(str(b)) for a, b in zip(left, right, strict=True))


def results(state: State) -> list[DriftItem]:
    items = []
    decisions = {d["id"]: d["action"] for d in state["plan"].get("decision_points", [])}
    for group in state["groups"]:
        gate = group.get("gate")
        delta = gate_delta(group)
        if delta is None or delta > Decimal(str(gate["min_delta"])):
            continue
        reason = f"{gate['metric']} difference {delta:.4g} ≤ {gate['min_delta']}. {gate.get('on_fail', '')}"
        decision = gate.get("decision_point") or gate.get("on_fail")
        if decision in decisions:
            reason += f" {decision} — {decisions[decision]}"
        items.append(DriftItem("results", "red", group["id"], group["link"], reason))
    return items
