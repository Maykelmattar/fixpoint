"""Soundness check of Eva facts against real executions (docs/PLAN.md Phase 2 quality controls 2-3, E1).

A program is run once on its sample input with the K2 tracer (fixpoint.tracer), whose steps are snapshots of the
variables in scope at entry to each executed line. Each snapshot is compared with the Eva facts of the same file:

Values. Let R be the real statements on line L of function F (statement facts other than loop/jump/block headers
and empty instructions). An observation of variable v at entry to L is compared only when every statement of R
has a `value` fact (lval v, when "before"): whichever statement of R runs first in the step, nothing on L has run
before it, so v must lie in that statement's fact, hence in the union of R's facts. A fact for only some of R
is not enough: a fact before the second statement covers only the runs that reach it (`if (c) y = n;`).
L must also be a complete source line (balanced parentheses, ends a statement or block, and so does the
previous line): GCC may attribute part of a statement that spans lines to its first line after a call has run
(`x =` / `f(&x);`), and such a snapshot is not the state before the statement.
Observations not compared are counted, never as passes, with these reasons:
    no_fact                R is empty or its single statement has no before fact for v
    multi_statement_line   some statement of R has no before fact for v
    multi_line_statement   L is not a complete source line
    shadowed_name          F's facts name a CIL-renamed v_N, so "v" may be another variable than the tracer's
    eva_uninitialized      Eva says v may be uninitialized there: the observed bits may be garbage
    unsupported_type       arrays, structs and other values the two sides do not both represent
    unreadable             the tracer could not read v
    non_finite             nan or inf
    unparsed_fact          Eva's value has a shape fixpoint.values does not parse
Integers (and plain char, read as signed on x86_64) must lie in Eva's set or interval (with its congruence);
floats in Eva's float interval (relative tolerance 1e-6 for float, 1e-11 for double: Eva prints 12 significant
digits, so a printed bound can be off by 5e-12 relative);
pointers are compared as addresses: NULL must be possible when observed and a non-NULL target when a non-NULL
address is observed, or the address must lie in an integer-shaped value.

Reachability. A line that executes must not be dead: it is a violation when every statement fact on the line
says unreachable, or when the line has no statement facts and every property on it has status dead.
A function that executes must not have `called: false`.

Undefined behavior. Eva's facts cover the executions without undefined behavior: after an alarm it keeps only
the states where the alarm did not happen. A run can still print the right output after reading an uninitialized
local or overflowing an int. The first undefined behavior of a run happens at a statement Eva still covers, so it
carries an Eva alarm that is neither valid nor dead. Hence a violation at a step before any line with such an
alarm has run is a real one; later violations go to `possible_ub` with the first alarm's step and line, are
reported apart, and do not fail the check.

Precision. For each compared (statement, variable) fact on lines with one real statement: Eva width / observed width over the run, where width
is max - min + 1 for integers and max - min for floats (a single observed value or singleton Eva value counts
as width 1 for integers). Unbounded Eva values are counted apart. The share of singleton Eva values is reported.

The trace's status decides what is used: traced_ok runs are fully compared; truncated runs (step cap) are
execution prefixes, so their values and executed lines are compared but their output is not checked; runs whose
output differs from output.txt (the input may not suit the program, or it has undefined behavior that Eva
assumes away) and failed runs are skipped and counted.
"""

from __future__ import annotations

import json
import math
import re
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from fixpoint import tracer

PSEUDO_KINDS = {"loop", "jump", "block"}
INT_WORDS = {"char", "short", "int", "long", "signed", "unsigned", "_Bool", "bool", "enum", "size_t", "ssize_t",
             "int8_t", "int16_t", "int32_t", "int64_t", "uint8_t", "uint16_t", "uint32_t", "uint64_t", "ptrdiff_t"}
FLOAT_TYPES = {"float": 1e-6, "double": 1e-11, "long double": 1e-11}
IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
RENAMED = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*?)_(\d+)$")


@dataclass
class Facts:
    """The facts of one program, indexed for the comparisons above."""

    real_statements: dict[tuple[str, int], list[int]] = field(default_factory=dict)  # (function, line) -> sids
    before: dict[tuple[int, str], dict] = field(default_factory=dict)  # (sid, lval) -> value fact
    line_reachable: dict[int, list[bool]] = field(default_factory=dict)  # line -> statement reachability
    line_properties: dict[int, list[str]] = field(default_factory=dict)  # line -> property statuses
    complete_lines: set[int] = field(default_factory=set)
    uncalled: set[str] = field(default_factory=set)
    renamed: dict[str, set[str]] = field(default_factory=dict)  # function -> base names CIL renamed
    alarm_lines: set[int] = field(default_factory=set)  # lines with an Eva property neither valid nor dead
    alarms: int = 0


_COMMENT_OR_LITERAL = re.compile(r'//[^\n]*|/\*[\s\S]*?\*/|"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\'')
_ENDS_STATEMENT = re.compile(r"(?:[;{}):]|\belse|\bdo)$")


def complete_lines(text: str) -> set[int]:
    """Lines that hold whole statements: balanced parentheses, end a statement or block, previous line too."""

    def blank(match: re.Match[str]) -> str:
        token = match.group(0)
        if token.startswith("/"):
            return "".join(char if char == "\n" else " " for char in token)
        return token[0] * 2  # an empty literal keeps the line's shape

    lines = _COMMENT_OR_LITERAL.sub(blank, text).split("\n")
    complete, previous_ends = set(), True
    for number, raw in enumerate(lines, 1):
        line = raw.strip()
        if not line:
            continue
        if line.startswith("#"):
            previous_ends = not line.endswith("\\")
            continue
        ends = bool(_ENDS_STATEMENT.search(line)) and line.count("(") == line.count(")")
        if ends and previous_ends:
            complete.add(number)
        previous_ends = ends
    return complete


def load_facts(path: Path, source: Path) -> Facts:
    facts = Facts(complete_lines=complete_lines(source.read_text(errors="replace")))
    statements: dict[tuple[str, int], set[int]] = defaultdict(set)
    name = source.name
    for line in path.read_text().splitlines():
        fact = json.loads(line)
        file = fact.get("file")
        if file is not None and Path(file).name != name:
            continue
        kind, function, line_no = fact["kind"], fact.get("function"), fact.get("line")
        if kind == "statement":
            facts.line_reachable.setdefault(line_no, []).append(bool(fact.get("reachable")))
            if fact.get("stmt_kind") not in PSEUDO_KINDS and fact.get("text", "").strip() not in ("", ";"):
                statements[(function, line_no)].add(fact["sid"])
        elif kind == "value":
            lval = fact["lval"]
            if (match := RENAMED.match(lval)) is not None:
                facts.renamed.setdefault(function, set()).add(match.group(1))
            if fact.get("when") == "before":
                facts.before[(fact["sid"], lval)] = fact
        elif kind == "function" and fact.get("tool") == "eva" and fact.get("called") is False:
            facts.uncalled.add(function)
        elif kind == "property" and line_no is not None:
            facts.line_properties.setdefault(line_no, []).append(fact.get("status", ""))
            if fact.get("tool") == "eva" and fact.get("status") not in ("valid", "dead"):
                facts.alarm_lines.add(line_no)
                if fact.get("status") != "assumed":
                    facts.alarms += 1
    facts.real_statements = {key: sorted(sids) for key, sids in statements.items()}
    return facts


def category(c_type: str) -> str:
    text = c_type.replace("const ", "").replace("volatile ", "").strip()
    if "[" in text:
        return "array"
    if "*" in text:
        return "pointer"
    if text in FLOAT_TYPES:
        return "float"
    if text.startswith(("struct", "union")):
        return "other"
    if all(word in INT_WORDS for word in text.split()):
        return "int"
    return "other"


def observed_number(value: Any, kind: str) -> float | int | None:
    if isinstance(value, bool):
        return int(value)
    if kind == "pointer" and isinstance(value, str) and value.startswith("0x"):
        return int(value, 16)
    if isinstance(value, str) and len(value) == 1 and kind == "int":  # plain char, signed on x86_64
        code = ord(value)
        return code - 256 if code > 127 else code
    if isinstance(value, (int, float)):
        return value
    return None


def contains(parsed: dict, kind: str, c_type: str, observed: float | int) -> bool | None:
    """True/False when Eva's value does/does not contain the observation, None when not comparable."""
    shape = parsed["shape"]
    if shape == "top":
        return True
    if kind == "pointer" and shape == "pointer":
        if any("garbled" in t or (t.startswith("NULL") and "+" in t) for t in parsed["targets"]):
            return None  # absolute addresses (NULL + offset) and garbled mixes: not compared
        if observed == 0:
            return parsed["may_be_null"]
        return any(not target.startswith("NULL") for target in parsed["targets"])
    if shape == "int_set":
        return int(observed) == observed and int(observed) in parsed["values"]
    if shape == "int_interval":
        if int(observed) != observed:
            return False
        low, high = parsed["min"], parsed["max"]
        if (low is not None and observed < low) or (high is not None and observed > high):
            return False
        if "modulus" in parsed:
            return (int(observed) - parsed["remainder"]) % parsed["modulus"] == 0
        return True
    if shape == "float" and kind == "float":
        tol = FLOAT_TYPES.get(c_type.replace("const ", "").strip(), 1e-11)
        low, high = parsed["min"], parsed["max"]
        return low - tol * abs(low) <= observed <= high + tol * abs(high)
    return None


def width(parsed: dict, kind: str) -> float | None:
    """Width of Eva's value (None: unbounded)."""
    shape = parsed["shape"]
    if shape in ("int_set", "int_interval") and parsed.get("min") is not None and parsed.get("max") is not None:
        return parsed["max"] - parsed["min"] + 1
    if shape == "float" and math.isfinite(parsed["min"]) and math.isfinite(parsed["max"]):
        return max(parsed["max"] - parsed["min"], 0.0)
    return None


@dataclass
class Result:
    status: str
    steps: int = 0
    compared: int = 0
    passed: int = 0
    violations: list[dict] = field(default_factory=list)
    not_comparable: dict[str, int] = field(default_factory=dict)
    precision: list[dict] = field(default_factory=list)
    alarms: int = 0
    possible_ub: list[dict] = field(default_factory=list)
    error: str = ""


def check_trace(trace: tracer.Trace, facts: Facts) -> Result:
    result = Result(status=trace.status, steps=len(trace.lines), alarms=facts.alarms)
    skipped: Counter[str] = Counter()
    observed: dict[tuple[int, str], list[float]] = defaultdict(list)
    reported: set[tuple] = set()

    first_alarm_step: int | None = None

    def report(key: tuple, violation: dict) -> None:  # once per site (and observed value), first step kept
        if key not in reported:
            reported.add(key)
            if first_alarm_step is None:
                result.violations.append(violation)
            else:  # the run may have had undefined behavior before this step, which Eva assumes away
                result.possible_ub.append({**violation, "first_alarm_step": first_alarm_step,
                                           "first_alarm_line": trace.lines[first_alarm_step]})

    for step, (line, function, values) in enumerate(zip(trace.lines, trace.functions, trace.values)):
        if step and first_alarm_step is None and trace.lines[step - 1] in facts.alarm_lines:
            first_alarm_step = step - 1
        reach = facts.line_reachable.get(line)
        properties = facts.line_properties.get(line, [])
        if (reach and not any(reach)) or (not reach and properties and all(s == "dead" for s in properties)):
            report(("dead", line), {"type": "dead_line_executed", "step": step, "function": function,
                                    "line": line})
        if function in facts.uncalled:
            report(("uncalled", function), {"type": "uncalled_function_executed", "step": step,
                                            "function": function, "line": line})
        sids = facts.real_statements.get((function, line), [])
        for name, value in values.items():
            if not sids:
                skipped["no_fact"] += 1
                continue
            line_facts = [facts.before.get((sid, name)) for sid in sids]
            if any(fact is None for fact in line_facts):
                skipped["no_fact" if len(sids) == 1 else "multi_statement_line"] += 1
                continue
            if line not in facts.complete_lines:
                skipped["multi_line_statement"] += 1
                continue
            if name in facts.renamed.get(function, ()) or RENAMED.match(name):
                skipped["shadowed_name"] += 1
                continue
            if any(f["parsed"].get("may_be_uninitialized") or f["parsed"]["shape"] == "uninitialized"
                   for f in line_facts):
                skipped["eva_uninitialized"] += 1
                continue
            c_type = line_facts[0].get("type", "")
            kind = category(c_type)
            if value is None:
                skipped["unreadable"] += 1
                continue
            if kind not in ("int", "float", "pointer"):
                skipped["unsupported_type"] += 1
                continue
            number = observed_number(value, kind)
            if number is None or (isinstance(number, float) and not math.isfinite(number)):
                skipped["non_finite" if value in ("nan", "inf", "-inf") or number is not None
                        else "unsupported_type"] += 1
                continue
            if any(f["parsed"]["shape"] == "other" for f in line_facts):
                skipped["unparsed_fact"] += 1
                continue
            verdicts = [contains(f["parsed"], kind, c_type, number) for f in line_facts]
            if True not in verdicts and None in verdicts:
                skipped["unsupported_type"] += 1
                continue
            result.compared += 1
            if True in verdicts:
                result.passed += 1
                if kind != "pointer" and len(sids) == 1:
                    observed[(sids[0], name)].append(number)
            else:
                report(("value", tuple(sids), name, str(value)), {
                    "type": "value_out_of_range", "step": step, "function": function, "line": line, "lval": name,
                    "observed": value, "eva": [f["value"] for f in line_facts], "c_type": c_type, "sids": sids,
                    "fact_ids": [f.get("id") for f in line_facts]})

    for (sid, name), numbers in observed.items():
        fact = facts.before[(sid, name)]
        kind = category(fact.get("type", ""))
        eva_width = width(fact["parsed"], kind)
        span = max(numbers) - min(numbers)
        obs_width = span + 1 if kind == "int" else span
        entry = {"kind": kind, "singleton": bool(fact.get("singleton")), "unbounded": eva_width is None}
        if obs_width == 0 and eva_width != 0:
            entry["point_observation"] = True  # one observed float vs an interval: no finite ratio
        elif eva_width is not None:
            entry["ratio"] = (eva_width / obs_width) if obs_width > 0 else (1.0 if eva_width == 0 else math.inf)
        result.precision.append(entry)
    result.not_comparable = dict(skipped)
    return result


def check_program(source: Path, facts_path: Path, stdin: str, expected: str | None, *, timeout: float = 60,
                  max_steps: int = 10000) -> Result:
    facts = load_facts(facts_path, source)
    trace = tracer.trace(source, stdin, timeout, expected=expected, max_steps=max_steps)
    if trace.status not in ("traced_ok", "truncated"):
        return Result(status=trace.status, steps=len(trace.lines), alarms=facts.alarms, error=trace.error[:500])
    return check_trace(trace, facts)


def summarize(results: dict[str, dict]) -> dict:
    """Aggregate per-program results (asdict(Result)) into the soundness.json summary."""
    status = Counter(r["status"] for r in results.values())
    executed = {k: r for k, r in results.items() if r["status"] in ("traced_ok", "truncated")}
    not_comparable: Counter[str] = Counter()
    violations, possible_ub = [], []
    per_kind: dict[str, list[dict]] = defaultdict(list)
    for key, r in executed.items():
        not_comparable.update(r["not_comparable"])
        violations += [{"program": key, "alarms": r["alarms"], **v} for v in r["violations"]]
        possible_ub += [{"program": key, **v} for v in r.get("possible_ub", [])]
        for entry in r["precision"]:
            per_kind[entry["kind"]].append(entry)

    precision = {}
    for kind, entries in sorted(per_kind.items()):
        ratios = sorted(e["ratio"] for e in entries if "ratio" in e)
        finite = [x for x in ratios if math.isfinite(x)]
        precision[kind] = {
            "facts": len(entries),
            "singleton_share": sum(e["singleton"] for e in entries) / len(entries),
            "unbounded_share": sum(e["unbounded"] for e in entries) / len(entries),
            "median_ratio": finite[len(finite) // 2] if finite else None,
            "point_observation_share": sum(1 for e in entries if e.get("point_observation")) / len(entries),
            "exact_share": sum(1 for x in finite if x == 1.0) / len(entries),
        }
    return {
        "programs": len(results),
        "programs_executed": len(executed),
        "programs_with_comparisons": sum(1 for r in executed.values() if r["compared"]),
        "status": dict(status),
        "values_compared": sum(r["compared"] for r in executed.values()),
        "values_passed": sum(r["passed"] for r in executed.values()),
        "not_comparable": dict(not_comparable),
        "violations": violations,
        "possible_ub": possible_ub,
        "precision": precision,
    }


def as_dict(result: Result) -> dict:
    return asdict(result)
