"""Turn facts into question/answer tasks about the code.

Every answer comes from a static analyzer, never from running the program. Families:

    value_range        values a variable can hold before a line           (Eva)
    branch             whether a condition can be true / can be false      (Eva)
    reachability       whether a line can ever execute                     (Eva)
    runtime_error      whether a runtime check can fail on some execution  (Eva + RTE)
    local_safety       whether a check holds for every caller of its function (WP + RTE)
    dependencies       which variables a function's result can depend on   (From)
    pointer_targets    which variables a memory access can touch           (Eva)
    loop_bound         at most how many iterations a loop runs             (Loop plugin, an estimate)

`certain` marks answers that follow from soundness alone: Eva and WP over-approximate,
so "this never happens" is proved, while "this can happen" may be an artifact of
imprecision. A taskset can keep only certain tasks, or weigh them differently.

`fixpoint tasks --balance MAX_SHARE` optionally caps each gold answer's share in
yes/no and pair families pooled across targets after per-target selection. Use
a fraction strictly between 0 and 1 (e.g. 0.6). Infeasible families are dropped.
The CLI records natural and retained counts in <out stem>.balance.json.
"""

import json
import random
import re
import sys
from collections import Counter, defaultdict
from collections.abc import Iterator
from pathlib import Path

from fixpoint.scoring import IDENTIFIER, base_names, dependency_names

# Identifiers in CIL/ACSL text that must appear in the code shown to the model: not ACSL
# built-ins (\valid_read, \aligned, ...), which are part of the check's language.
CODE_NAME = re.compile(r"(?<![\\\w])[A-Za-z_]\w*")

RUNTIME_CHECKS = {
    "mem_access": "memory access",
    "index_bound": "array index",
    "signed_overflow": "signed overflow",
    "unsigned_overflow": "unsigned overflow",
    "division_by_zero": "division by zero",
    "shift": "shift amount",
    "initialization": "initialization",
    "pointer_value": "pointer value",
    "float_to_int": "float to int conversion",
    "pointer_comparison": "pointer comparison",
    "differing_blocks": "pointer subtraction",
    "pointer_alignment": "pointer alignment",
}
FORMATS = {
    "range": "as [min, max]",
    "pair": "as two words separated by a comma: whether it can be true, then whether it can be false "
    "(e.g. `true, false`)",
    "yes_no": "as yes or no",
    "names": "as a comma-separated list of variable names (or `none`)",
    "count": "as a single integer",
}


def function_span(lines: list[str], start: int) -> tuple[int, int]:
    """Lines of the function whose definition starts at `start` (1-based, inclusive)."""
    depth, opened, i = 0, False, start - 1
    in_comment = False
    while i < len(lines):
        text = re.sub(r'"(\\.|[^"\\])*"|\'(\\.|[^\'\\])*\'', "", lines[i])
        j = 0
        while j < len(text):
            if in_comment:
                if text.startswith("*/", j):
                    in_comment, j = False, j + 1
            elif text.startswith("/*", j):
                in_comment, j = True, j + 1
            elif text.startswith("//", j):
                break
            elif text[j] == "{":
                depth, opened = depth + 1, True
            elif text[j] == "}":
                depth -= 1
            j += 1
        if opened and depth == 0:
            return start, i + 1
        i += 1
    return start, len(lines)


def numbered(lines: list[str], first: int, last: int) -> str:
    return "\n".join(f"{n:4d} | {lines[n - 1]}" for n in range(first, last + 1))


class Context:
    """Source text shown with each task: the whole file when it is short, else the function."""

    def __init__(self, facts: list[dict], max_lines: int):
        self.max_lines = max_lines
        self.lines: dict[str, list[str]] = {}
        self.shown: dict[tuple[str, str], set[str]] = {}
        self.functions = {(f["path"], f["function"]): f["line"] for f in facts if f["kind"] == "function"}

    def source(self, path: str) -> list[str]:
        if path not in self.lines:
            self.lines[path] = Path(path).read_text(errors="replace").splitlines()
        return self.lines[path]

    def render(self, fact: dict) -> tuple[str, str]:
        lines = self.source(fact["path"])
        if len(lines) <= self.max_lines:
            return "a C program", numbered(lines, 1, len(lines))
        start = self.functions.get((fact["path"], fact["function"]), fact["line"])
        first, last = function_span(lines, start)
        return f"the function `{fact['function']}` of a larger C program", numbered(lines, first, last)

    def visible(self, fact: dict, *texts: str) -> bool:
        """Whether every identifier in `texts` appears in the code shown with the task.

        Eva works on CIL, which adds variables the source does not have (`__retres`,
        `tmp_0`, ...); questions about them cannot be answered from the code.
        """
        shown = self.identifiers(fact)
        return all(name in shown for text in texts for name in CODE_NAME.findall(text))

    def shown_names(self, fact: dict, names: set[str]) -> set[str]:
        shown = self.identifiers(fact)
        return {name for name in names if name in shown}

    def identifiers(self, fact: dict) -> set[str]:
        key = (fact["path"], fact["function"])
        if key not in self.shown:
            self.shown[key] = set(IDENTIFIER.findall(self.render(fact)[1]))
        return self.shown[key]


def prompt(context: Context, fact: dict, entry: str, question: str, answer_format: str) -> str:
    what, code = context.render(fact)
    return (
        f"Here is {what} (line numbers on the left of `|`). Executions start at `{entry}`.\n\n"
        f"```c\n{code}\n```\n\n{question}\n\n"
        f"Give your final answer inside <answer></answer> tags, {FORMATS[answer_format]}."
    )


def task(fact: dict, family: str, text: str, answer_format: str, answer, certain: bool) -> dict:
    return {
        "family": family,
        "prompt": text,
        "format": answer_format,
        "answer": answer,
        "certain": certain,
        "target": fact["target"],
        "function": fact["function"],
        "file": fact["file"],
        "line": fact["line"],
        "fact": fact["id"],
    }


# The alarm kinds a MOPSA proof settles. A proof covers an Eva alarm when every MOPSA check of its kind on the line is
# safe, so MOPSA must check every operation an alarm of that kind can come from, with the same condition. Checked on
# small programs with MOPSA 1.2 on 2026-12-24:
# - index_bound is left out: MOPSA checks an access against the whole object, so a[0][j] with j = 3 inside int a[3][3],
#   or s.arr[k] inside a struct, is safe for MOPSA while Eva's `j < 3` fails;
# - shift is left out: MOPSA checks the shift amount, not Eva's `0 ≤ x` for a negative left operand;
# - signed_overflow with `/` is left out: Eva writes INT_MIN % -1 as `a / b ≤ 2147483647`, which MOPSA does not check;
# - pointer comparisons are left out: Eva's kind is ptr_comparison, and MOPSA has no check for some (p + m == q).
# MOPSA's memory check covers null, freed and string-literal memory, but not a write to a const object (`\valid(p)`
# with p to a const global is safe for MOPSA): writes are not settled in a file that declares something const. Its
# overflow check covers +, -, *, unary minus, ++ and << results. MOPSA places a check from a macro on the line that
# uses the macro, as Eva does.
MOPSA_PROVES = ("mem_access", "signed_overflow", "division_by_zero")


def mopsa_settles(kind: str, check: str, source: list[str], line: int) -> bool:
    """Whether MOPSA's checks on `line` can settle an Eva alarm of `kind` on that line.

    Eva puts every alarm of a statement on the line where the statement starts; MOPSA puts each check on the line
    where its sub-expression starts. So MOPSA settles only alarms on a line that holds whole statements (brackets
    balanced, ending with `;`, `}` or a `{` that opens a block): then every check of the statement is on that line."""
    from fixpoint.meaning import blank  # meaning imports nothing from here; deferred to keep the modules apart

    if kind not in MOPSA_PROVES or (kind == "signed_overflow" and "/" in check):
        return False
    if kind == "mem_access" and check.startswith("\\valid(") and any(re.search(r"\bconst\b", t) for t in source):
        return False
    text = blank(source[line - 1]).strip() if 0 < line <= len(source) else ""
    if not text or text[-1] not in ";{}" or text.count("(") != text.count(")") or text.count("[") != text.count("]"):
        return False
    # A trailing `{` must open a block (after `)`, `else` or `do`), not a brace initializer that goes on: in
    # `int c[2] = {` / `q[n], 0 };` Eva's alarm for q[n] is on the first line and MOPSA's check on the second.
    return text[-1] != "{" or bool(re.search(r"(\)|\belse|\bdo)\s*\{$", text))


def mopsa_verdicts(facts: list[dict]) -> dict[tuple[str, int, str], list[str]]:
    """MOPSA's verdicts per (file, line, RTE alarm kind)."""
    verdicts = defaultdict(list)
    for fact in facts:
        if fact["kind"] == "check":
            for rte_kind in fact["rte_kinds"]:
                verdicts[(Path(fact["file"]).name, fact["line"], rte_kind)].append(fact["status"])
    return verdicts


def candidates(facts: list[dict], context: Context, entry: str) -> Iterator[dict]:
    seen = set()
    every = "Consider every possible execution of the program."
    mopsa = mopsa_verdicts(facts)
    for fact in facts:
        kind, line = fact["kind"], fact["line"]
        if kind == "value" and fact["when"] == "before" and fact["parsed"]["shape"] in ("int_set", "int_interval"):
            parsed = fact["parsed"]
            key = ("value", fact["function"], line, fact["lval"])
            if parsed.get("min") is None or parsed.get("max") is None or key in seen:
                continue
            if not context.visible(fact, fact["lval"]):
                continue
            seen.add(key)
            question = (
                f"{every} Just before line {line} executes, which values can `{fact['lval']}` hold? "
                "Give the smallest integer range containing all of them."
            )
            yield task(fact, "value_range", prompt(context, fact, entry, question, "range"),
                       "range", [parsed["min"], parsed["max"]], certain=False)
        elif kind == "condition" and context.visible(fact, fact["cond"]):
            question = f"{every} At line {line}, can the condition `{fact['cond']}` be true? Can it be false?"
            answer = [fact["can_be_true"], fact["can_be_false"]]
            yield task(fact, "branch", prompt(context, fact, entry, question, "pair"), "pair", answer,
                       certain=not all(answer))
        elif kind == "statement" and fact["text"]:
            key = ("reach", fact["function"], line)
            if key in seen:
                continue
            seen.add(key)
            question = f"{every} Can line {line} ever execute?"
            yield task(fact, "reachability", prompt(context, fact, entry, question, "yes_no"), "yes_no",
                       fact["reachable"], certain=not fact["reachable"])
        elif kind == "property" and fact["property_kind"] in RUNTIME_CHECKS and fact["status"] in ("valid", "unknown"):
            check = fact["property"].split(":", 1)[-1].strip()
            name = RUNTIME_CHECKS[fact["property_kind"]]
            if not context.visible(fact, check):
                continue
            if fact["tool"] == "eva":
                # Both analyzers are sound: the check cannot fail if either proves it, Eva for
                # this alarm or MOPSA for every check of that kind on the line (for the kinds of MOPSA_PROVES).
                verdicts = mopsa.get((Path(fact["file"]).name, line, fact["property_kind"]), [])
                if not mopsa_settles(fact["property_kind"], check, context.source(fact["path"]), line):
                    verdicts = []
                provers = [tool for tool, proved in (("eva", fact["status"] == "valid"),
                                                     ("mopsa", bool(verdicts) and set(verdicts) == {"safe"}))
                           if proved]
                question = (f"{every} At line {line}, the {name} check `{check}` guards against undefined "
                            "behavior. Can it fail on some execution?")
                item = task(fact, "runtime_error", prompt(context, fact, entry, question, "yes_no"), "yes_no",
                            not provers, certain=bool(provers))
                yield {**item, "proved_by": provers}
            elif fact["tool"] == "wp":
                question = (f"At line {line}, the {name} check `{check}` guards against undefined behavior. "
                            f"Does it hold whatever the arguments and global state `{fact['function']}` is "
                            "called with?")
                yield task(fact, "local_safety", prompt(context, fact, entry, question, "yes_no"), "yes_no",
                           fact["status"] == "valid", certain=fact["status"] == "valid")
        elif kind == "dependencies":
            # Only names the code shows: From also reports libc state such as __fc_random_counter.
            names = dependency_names(fact["dependencies"])
            if names is None or (names and not (names := context.shown_names(fact, names))):
                continue
            question = (f"{every} Which parameters and global variables can the value returned by "
                        f"`{fact['function']}` depend on?")
            yield task(fact, "dependencies", prompt(context, fact, entry, question, "names"), "names",
                       sorted(names), certain=False)
        elif kind == "loop_bound":
            question = f"{every} Each time the loop at line {line} is entered, at most how many iterations can it run?"
            yield task(fact, "loop_bound", prompt(context, fact, entry, question, "count"), "count",
                       fact["max_iterations"], certain=False)
        elif kind == "address":
            names = context.shown_names(fact, base_names(fact["targets"]))
            if not names or not context.visible(fact, fact["lval"]):
                continue
            question = f"{every} At line {line}, which variables can the access `{fact['lval']}` read or write?"
            yield task(fact, "pointer_targets", prompt(context, fact, entry, question, "names"), "names",
                       sorted(names), certain=False)


def _class_cap(sizes: list[int], max_share: float) -> int:
    """Largest feasible class size, or zero if even equal shares are too large."""
    # For a given largest class k, clipping every class to k maximizes the
    # total, hence minimizes the majority share. That share only grows with k.
    low, high = 0, max(sizes)
    while low < high:
        k = (low + high + 1) // 2
        if k / sum(min(size, k) for size in sizes) <= max_share:
            low = k
        else:
            high = k - 1
    return low


def _class_counts(items: list[dict]) -> dict[str, Counter[str]]:
    counts = defaultdict(Counter)
    for item in items:
        counts[item["family"]][json.dumps(item["answer"])] += 1
    return dict(counts)


def balance(tasks: list[dict], max_share: float, seed: int) -> tuple[list[dict], dict]:
    """Subsample yes/no and pair families across targets, preserving the original tasks."""
    if not 0 < max_share < 1:
        raise ValueError("max_share must be strictly between 0 and 1")
    kept, dropped = [], []
    families = defaultdict(lambda: defaultdict(list))
    # Fact ids are assigned at extraction, before the generation shuffle.
    for item in sorted(tasks, key=lambda t: (t["target"], t["fact"])):
        if item["format"] in ("yes_no", "pair"):
            families[item["family"]][json.dumps(item["answer"])].append(item)
        else:
            kept.append(item)

    for family, classes in sorted(families.items()):
        cap = _class_cap([len(items) for _, items in sorted(classes.items())], max_share)
        if not cap:
            dropped.append(family)
            reason = "only one answer class" if len(classes) == 1 else f"only {len(classes)} answer classes"
            print(f"warning: dropping {family} ({reason} for --balance {max_share})", file=sys.stderr)
            continue
        rng = random.Random(f"{seed}:balance:{family}")
        for _, items in sorted(classes.items()):
            kept.extend(rng.sample(items, cap) if len(items) > cap else items)

    return kept, {
        "max_share": max_share,
        "seed": seed,
        "natural": _class_counts(tasks),
        "kept": _class_counts(kept),
        "dropped": dropped,
    }


def generate(
    facts_files: list[Path], max_per_family: int, max_lines: int, seed: int = 0,
    *, max_share: float | None = None, balance_report: dict | None = None,
) -> list[dict]:
    """Select up to `max_per_family` per target and family, certain tasks first.

    With `max_share`, balance the pooled selection and fill `balance_report` if supplied.
    """
    tasks = []
    for path in facts_files:
        facts = [json.loads(line) for line in path.read_text().splitlines()]
        if not facts:
            continue
        summary_path = path.parent / "summary.json"
        entry = "main"
        if summary_path.exists():
            entry = json.loads(summary_path.read_text()).get("main", "main")
        by_family = defaultdict(list)
        for item in candidates(facts, Context(facts, max_lines), entry):
            by_family[item["family"]].append(item)
        rng = random.Random(f"{seed}:{facts[0]['target']}")
        for items in by_family.values():
            rng.shuffle(items)
            items.sort(key=lambda item: not item["certain"])
            tasks.extend(items[:max_per_family])
    if max_share is not None:
        tasks, report = balance(tasks, max_share, seed)
        if balance_report is not None:
            balance_report.update(report)
    # Mixed order, so the first N tasks (vf-eval -n N) cover every family and target.
    random.Random(seed).shuffle(tasks)
    for i, item in enumerate(tasks):
        item["id"] = f"{item['target']}:{item['family']}:{i}"
    return tasks


def shuffled_answers(rows: list[dict], seed: int) -> list[dict]:
    """The format control's reward targets: answers permuted within each family, seeded.

    Prompt order, task ids and each family's answer frequencies are kept. Every family has one answer format, so a
    permuted answer still has its task's format.
    """
    answers = defaultdict(list)
    for row in rows:
        answers[row["family"]].append(row["answer"])
    rng = random.Random(seed)
    for values in answers.values():
        rng.shuffle(values)
    return [dict(row, answer=answers[row["family"]].pop()) for row in rows]
