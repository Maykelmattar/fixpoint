"""Normalize the raw analyzer outputs into one facts.jsonl per target.

Every fact has: id, target, tool, kind, function, file, line, plus kind-specific fields.
Kinds: function, statement, value, address, condition, loop, dependencies (from the
fixpoint plugin), property (one row of a Report CSV: an alarm or annotation and the
status Eva or WP gave it), check (one of MOPSA's checks: safe, warning or error) and
loop_bound (the Loop plugin's estimate of a loop's iterations) and nonterm (a statement Nonterm
proves no execution gets past). Only facts about the target's own sources are kept, not
Frama-C's libc.
"""

import csv
import json
import re
from collections import Counter
from collections.abc import Iterator
from pathlib import Path

from fixpoint.values import parse_value

# Report CSV statuses, from strongest to weakest claim.
STATUS = {
    "Valid": "valid",
    "Considered valid": "assumed",
    "Partially proven": "valid_under_hypotheses",
    "Unknown": "unknown",
    "Invalid": "invalid",
    "Invalid under hypotheses": "invalid_under_hypotheses",
    "Dead": "dead",
}


def plugin_facts(path: Path) -> Iterator[dict]:
    for line in path.read_text().splitlines():
        fact = json.loads(line)
        if "kind" in fact:  # a statement's own kind (assign, call, if, ...)
            fact["stmt_kind"] = fact.pop("kind")
        fact["kind"] = fact.pop("fact")
        if fact["kind"] == "value":
            fact["parsed"] = parse_value(fact["value"])
        yield fact


def report_facts(path: Path, tool: str) -> Iterator[dict]:
    with path.open(newline="") as f:
        for row in csv.DictReader(f, delimiter="\t"):
            # "precondition of memcpy" -> kind "precondition", callee "memcpy"
            kind, _, callee = row["property kind"].partition(" of ")
            yield {
                "tool": tool,
                "kind": "property",
                "function": row["function"],
                "file": f"{row['directory']}/{row['file']}" if row["directory"] else row["file"],
                "line": int(row["line"]) if row["line"].isdigit() else None,
                "property_kind": kind,
                **({"callee": callee} if callee else {}),
                "status": STATUS.get(row["status"], row["status"]),
                "property": row["property"],
            }


LOOP_BOUND = re.compile(r"^\s+(?P<file>\S+):(?P<line>\d+): (?P<bound>\d+)$")


def loop_bound_facts(log: Path) -> list[dict]:
    """The Loop plugin's bounds, from the `[loop] Maximum number of iterations by loop:` block.

    The bounds are the plugin's estimates for configuring Eva, not proved properties. The
    block is printed again after each -then stage; each loop is kept once.
    """
    facts, in_block = {}, False
    for line in log.read_text(errors="replace").splitlines():
        if line.startswith("[loop] Maximum number of iterations by loop"):
            in_block = True
        elif in_block and (match := LOOP_BOUND.match(line)):
            facts[(match["file"], int(match["line"]))] = {
                "tool": "loop", "kind": "loop_bound", "function": None, "file": match["file"],
                "line": int(match["line"]), "max_iterations": int(match["bound"]),
            }
        else:
            in_block = False
    return list(facts.values())


NONTERM = re.compile(r"^\[nonterm:(?P<category>stmt|unreachable)\] (?P<file>[^:\s]+):(?P<line>\d+): Warning: ?(?P<text>.*)$")
NONTERM_STATEMENT = re.compile(r"^(?:non-terminating|unreachable) (?P<statement>.+?)(?: stack.*)?$")
NONTERM_STACK = re.compile(r"stack(?: \d+)?: (?P<function>\w+) ::")


def nonterm_facts(log: Path) -> list[dict]:
    """Nonterm's warnings: statements that, according to Eva, never terminate.

    `stmt` warnings mark a loop or call that every execution reaching it stays in forever;
    `unreachable` ones a return no execution reaches, although its function is called.
    Both follow from Eva's over-approximation, so they hold for every execution. A warning
    spans the header line and the indented lines after it (the call stacks).
    """
    facts, current = [], None
    for line in log.read_text(errors="replace").splitlines():
        if match := NONTERM.match(line):
            current = {"category": match["category"], "file": match["file"], "line": int(match["line"]),
                       "text": match["text"].strip()}
            facts.append(current)
        elif current and line.startswith(" "):
            current["text"] = f"{current['text']} {line.strip()}".strip()
        else:
            current = None
    result = {}
    for fact in facts:
        statement = NONTERM_STATEMENT.match(fact["text"])
        stack = NONTERM_STACK.search(fact["text"])
        result[(fact["file"], fact["line"], fact["category"])] = {
            "tool": "nonterm", "kind": "nonterm", "function": stack["function"] if stack else None,
            "file": fact["file"], "line": fact["line"],
            "verdict": "non-terminating" if fact["category"] == "stmt" else "unreachable",
            "statement": statement["statement"] if statement else fact["text"],
        }
    return list(result.values())


def collect(
    target: str, sources: list[Path], plugin: Path | None, reports: dict[str, Path], extra: list[dict] = ()
) -> list[dict]:
    """Facts about the target's sources, each with `path`: the absolute source file.

    `extra` holds facts from other tools (MOPSA's checks); those without a function get the
    function Eva places at the same file and line.
    """
    by_name = {source.name: source for source in sources}
    facts = list(plugin_facts(plugin)) if plugin else []
    for tool, report in reports.items():
        facts.extend(report_facts(report, tool))
    functions = {(Path(f["file"]).name, f["line"]): f["function"] for f in facts if f["kind"] == "statement"}
    for fact in extra:
        fact["function"] = fact["function"] or functions.get((Path(fact["file"]).name, fact["line"]))
        facts.append(fact)
    kept = [fact for fact in facts if Path(fact.get("file") or "").name in by_name and fact.get("function")]
    for i, fact in enumerate(kept):
        fact.update(id=f"{target}:{i}", target=target, path=str(by_name[Path(fact["file"]).name]))
    return kept


def write(facts: list[dict], path: Path) -> None:
    with path.open("w") as f:
        for fact in facts:
            f.write(json.dumps(fact) + "\n")


def summary(facts: list[dict]) -> dict:
    by_kind = Counter(f"{fact['tool']}:{fact['kind']}" for fact in facts)
    statuses = Counter(
        f"{fact['tool']}:{fact['property_kind']}:{fact['status']}" for fact in facts if fact["kind"] == "property"
    )
    statuses.update(f"mopsa:{fact['check']}:{fact['status']}" for fact in facts if fact["kind"] == "check")
    shapes = Counter(fact["parsed"]["shape"] for fact in facts if fact["kind"] == "value")
    return {"facts": len(facts), "by_kind": dict(by_kind), "value_shapes": dict(shapes), "properties": dict(statuses)}
