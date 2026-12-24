#!/usr/bin/env python3
"""TRACED's static execution estimation task, regenerated with the K2 tracer (TRACED's data is not released).

    scripts/p3/exec_data.py --codenet $CODENET --inputs code-bench/third_party/TRACED_ICSE_24/tracer/all_input_output.json \\
        --split data/p2/traced_exec --out data/p3/exec --jobs 10

One example is one accepted C submission run on one of its problem's CodeNet inputs. As in TRACED, the model sees
the input (`entry_variables`) and the code (`src_seq`, one space between C tokens), and predicts:
- coverage: for every branch, whether this run takes it. `<mask>` marks the start of each branch, as in TRACED's
  `if (c) {[MASK] ...} else {[MASK] ...}`; `branch_seq` holds 1 or 0 on that word. Branches are the then and else
  bodies of `if`, the bodies of `for` and `while`, and each `case` or `default` of a `switch`.
- runtime values: for every variable occurrence on a line that ran, TRACED's quantized value (`value_seq`, the names
  of the release's QUANTIZED_VALUE) in the state after the last run of that line (TRACED: "the last occurring
  execution of each line").

So that lines tell branches and statements apart, the program is traced as rewritten with each statement, branch
body and `case` on its own line. Only whitespace changes, so the words are those of the original program. A branch
is taken when gcov counts one of its lines; a branch with no line of code gets no label. The state after a line is
the tracer's snapshot at the next step of the same call. The last line of a call has no next step there and gives
its own snapshot, taken before it runs: on that line only, a variable it assigns may show its old value. A variable
missing from the snapshot gets no label.

Sources that ask for optimization (`#pragma GCC optimize`, `__attribute__((optimize))`) or have a literal continued
on the next line are not used (`unsupported`).

Only runs that end normally with the expected output (`traced_ok`) are kept: TRACED traced valid inputs. Runs past
the step cap (`truncated`) have no coverage and are dropped. To save tracing time, each pair first runs natively
(the tracer's build, 10 s): a run that fails, prints another output, or counts more than MAX_LINE_RUNS line runs in
gcov could not be kept, and is not traced. Problems come from TRACED's own split
(scripts/p2/traced_exec_split.py, held out of the Fixpoint corpus); train problems are all the others with inputs.
Each problem's (submission, input) pairs are shuffled with the seed and traced in that order until the problem has
`--cap` kept runs or `--attempts` tries.
"""

import argparse
import concurrent.futures
import csv
import json
import os
import random
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from fixpoint.tracer import GCC, _gcov, _run, trace  # noqa: E402

TOKEN = re.compile(r"""//[^\n]*|/\*.*?\*/|"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'|[A-Za-z_]\w*|\.?\d(?:[\w.]|[eEpP][+-])*"""
                   r"""|\.\.\.|->|\+\+|--|<<=?|>>=?|[<>!=]=|&&|\|\||[-+*/%&|^]=|##|\S""", re.S)
DIRECTIVE = re.compile(r"^[ \t]*#")
# Optimization requested in the source overrides the tracer's -O0, so gdb reads stale or optimized-out values.
OPTIMIZE = re.compile(r"#\s*pragma\s+GCC\s+optimize|\boptimize\s*\(|__attribute__\s*\(\(\s*(__)?optimize")
HEADERS = {"if", "for", "while", "switch"}
MASK = "<mask>"
SPLITS = {"train": 8, "valid": 8, "test": 80}  # kept runs per problem (TRACED: up to 200 traces per challenge)
MAX_STEPS = 10000
# Screen before tracing: with one statement per line, gcov's line count total is 0.88 to 1.49 times the traced steps
# (161 runs), so above this total a run is past MAX_STEPS and would be dropped as truncated.
MAX_LINE_RUNS = 20000


def relayout(source: str) -> tuple[str, list[tuple[str, int, bool]]]:
    """The program with each statement on its own line, and its tokens as (text, line, in a directive).

    Preprocessor lines (with their continuations) are kept as they are. Elsewhere comments are dropped, and a line
    ends after `;` outside parentheses, after `{` and `}`, after the `)` closing an if/for/while/switch header, after
    `else` and `do`, and after the `:` of `case` and `default`.
    """
    if OPTIMIZE.search(source):
        raise ValueError("the source asks for optimization, which the tracer's -O0 build would not honour")
    out_lines: list[str] = []
    toks: list[tuple[str, int, bool]] = []
    chunk: list[str] = []

    def flush() -> None:
        text = "\n".join(chunk)
        chunk.clear()
        line: list[str] = []
        depth, header, pending, labelled = 0, None, False, False

        def end() -> None:
            if line:
                out_lines.append(" ".join(line))
                line.clear()

        for m in TOKEN.finditer(text):
            tok = m.group()
            if tok.startswith(("//", "/*")):
                continue
            if "\n" in tok:
                raise ValueError("a token spans lines (a literal continued with a backslash)")
            if pending and tok != "(":
                pending = False
            line.append(tok)
            toks.append((tok, len(out_lines) + 1, False))
            if tok in HEADERS:
                pending = True
            elif tok == "(":
                if pending:
                    header, pending = depth, False
                depth += 1
            elif tok == ")":
                depth -= 1
                if header is not None and depth == header:
                    header = None
                    end()
            elif tok in ("case", "default") and depth == 0:
                labelled = True
            elif tok == ":" and labelled and depth == 0:
                labelled = False
                end()
            elif tok in ("{", "}", "else", "do") or (tok == ";" and depth == 0):
                end()
        end()

    lines = source.splitlines()
    i = 0
    while i < len(lines):
        if DIRECTIVE.match(lines[i]):
            flush()
            while True:
                out_lines.append(lines[i])
                for m in TOKEN.finditer(lines[i]):
                    if not m.group().startswith(("//", "/*")) and m.group() != "\\":
                        toks.append((m.group(), len(out_lines), True))
                if not lines[i].endswith("\\") or i + 1 >= len(lines):
                    break
                i += 1
        else:
            chunk.append(lines[i])
        i += 1
    flush()
    return "\n".join(out_lines) + "\n", toks


def matching(toks: list[tuple[str, int, bool]], i: int) -> int:
    """Index of the bracket closing toks[i]."""
    pairs = {"(": ")", "{": "}", "[": "]"}
    want, depth = pairs[toks[i][0]], 0
    for j in range(i, len(toks)):
        if toks[j][0] == toks[i][0]:
            depth += 1
        elif toks[j][0] == want:
            depth -= 1
            if depth == 0:
                return j
    return len(toks) - 1


def statement(toks: list[tuple[str, int, bool]], i: int, found: list[tuple[int, int, int]]) -> int:
    """Index of the last token of the statement starting at i; appends (mask position, first, last) of branches."""
    n = len(toks)
    if i >= n:
        return n - 1
    tok = toks[i][0]
    if tok == "{":
        close = matching(toks, i)
        j = i + 1
        while j < close:
            j = statement(toks, j, found) + 1
        return close
    if tok in ("if", "for", "while", "switch") and i + 1 < n and toks[i + 1][0] == "(":
        body = matching(toks, i + 1) + 1
        if tok == "switch":
            return switch(toks, body, found)
        last = statement(toks, body, found)
        found.append(branch(toks, body, last))
        if tok == "if" and last + 1 < n and toks[last + 1][0] == "else":
            other = statement(toks, last + 2, found)
            found.append(branch(toks, last + 2, other))
            return other
        return last
    if tok == "do":
        last = statement(toks, i + 1, found)
        j = last + 1
        if j < n and toks[j][0] == "while" and j + 1 < n and toks[j + 1][0] == "(":
            j = matching(toks, j + 1) + 1
        return j if j < n and toks[j][0] == ";" else j - 1
    depth = 0
    for j in range(i, n):
        t = toks[j][0]
        if t == "{" and depth == 0 and j > i and toks[j - 1][0] == ")":
            return j - 1  # `f(...) {`: a function definition's head, or a macro used as a loop header
        if t in "([{":
            depth += 1
        elif t in ")]}":
            if depth == 0:  # a stray closer (unbalanced across #if branches) ends the statement before it,
                return j - 1 if j > i else i  # or is a statement of its own, so every call moves on
            depth -= 1
        elif t == ";" and depth == 0:
            return j
    return n - 1


def branch(toks: list[tuple[str, int, bool]], first: int, last: int) -> tuple[int, int, int]:
    """(mask position, first and last token of the code that runs when the branch is taken)."""
    if toks[first][0] == "{":
        return first + 1, first + 1, matching(toks, first) - 1
    return first, first, last


def switch(toks: list[tuple[str, int, bool]], body: int, found: list[tuple[int, int, int]]) -> int:
    """A switch body: each case or default section is a branch, from its label's `:` to the next label at this level."""
    if body >= len(toks) or toks[body][0] != "{":
        return statement(toks, body, found)
    close = matching(toks, body)
    labels: list[tuple[int, int]] = []  # (first token of the label, first token after its colon)
    j = body + 1
    while j < close:
        if toks[j][0] in ("case", "default"):
            k = j
            while k < close and toks[k][0] != ":":
                k += 1
            labels.append((j, k + 1))
            j = k + 1
            continue
        j = statement(toks, j, found) + 1
    for s, (_, start) in enumerate(labels):
        end = (labels[s + 1][0] if s + 1 < len(labels) else close) - 1
        found.append((start, start, end))
    return close


def strip(tok: str) -> str:
    """The word the model sees: whitespace inside literals is deleted, as in the Fixpoint corpus and TRACED."""
    return re.sub(r"\s", "", tok)


def example(source: str, stdin: str, result) -> dict | None:
    """Words and labels of one kept run of the rewritten program `source` (relayout output)."""
    _, toks = relayout(source)
    found: list[tuple[int, int, int]] = []
    i = 0
    while i < len(toks):
        if toks[i][2]:
            i += 1
            continue
        i = statement(toks, i, found) + 1
    counts = {int(k): v for k, v in result.line_coverage.items()}
    masks: dict[int, int] = {}
    for pos, first, last in found:
        lines = {toks[k][1] for k in range(first, last + 1)} if first <= last else set()
        code = [line for line in lines if line in counts]
        if code:
            masks[pos] = int(any(counts[line] > 0 for line in code))

    after: dict[int, dict[str, str]] = {}  # line -> categories after its last run
    nxt: dict[int, int] = {}
    for k in range(len(result.lines) - 1, -1, -1):
        line, j = result.lines[k], nxt.get(result.calls[k])
        nxt[result.calls[k]] = k
        if line in after:
            continue
        if j is None:
            after[line] = result.categories[k]
            continue
        # A name in the next snapshot can be another variable once a block ends (shadowing): keep it only if it is
        # the variable seen on this line, or one this line declares.
        before = result.declared[k]
        after[line] = {name: cat for name, cat in result.categories[j].items()
                       if result.declared[j][name] in (before.get(name), line)}

    words, branches, values = [], [], []
    for k, (tok, line, directive) in enumerate(toks):
        if k in masks:
            words.append(MASK)
            branches.append(str(masks[k]))
            values.append("##")
        word = strip(tok)
        member = k > 0 and toks[k - 1][0] in (".", "->")
        state = after.get(line) if not directive and not member and re.fullmatch(r"[A-Za-z_]\w*", tok) else None
        words.append(word)
        branches.append("##")
        values.append(state.get(tok, "##") if state else "##")
    if not masks and all(v == "##" for v in values):
        return None
    return {"entry_variables": " ".join(stdin.split()), "src_seq": " ".join(words),
            "branch_seq": " ".join(branches), "value_seq": " ".join(values)}


def screen(source: Path, stdin: str, expected: str, timeout: float = 10) -> str | None:
    """Run the tracer's build natively: why the run could not be kept, or None if it should be traced."""
    import tempfile
    import time

    with tempfile.TemporaryDirectory() as directory:
        work = Path(directory)
        (work / "program.c").write_bytes(source.read_bytes())
        (work / "stdin").write_bytes(stdin.encode())
        run = lambda args: _run(work, time.monotonic() + timeout, MAX_STEPS, args, check=False)  # noqa: E731
        try:
            if run([*GCC, "-no-pie", "-lm", "-o", "program"]).returncode:
                return "compile_fail"
            if run(["sh", "-c", "./program < stdin > stdout"]).returncode:
                return "native_error"
            out = (work / "stdout").read_bytes().decode(errors="replace")
            if out.replace("\r\n", "\n").removesuffix("\n") != expected.replace("\r\n", "\n").removesuffix("\n"):
                return "native_mismatch"
            _, lines = _gcov(run(["gcov", "-b", "-t", "-j", "program.c"]).stdout)
        except Exception:  # noqa: BLE001 - a timeout or a failed tool: the run is not traced
            return "native_timeout"
        return "too_long" if sum(lines.values()) > MAX_LINE_RUNS else None


def accepted(codenet: Path, problem: str) -> list[str]:
    path = codenet / "metadata" / f"{problem}.csv"
    if not path.is_file():
        return []
    with path.open(newline="") as f:
        subs = {r["submission_id"] for r in csv.DictReader(f) if r["language"] == "C" and r["status"] == "Accepted"}
    return sorted(s for s in subs if (codenet / "data" / problem / "C" / f"{s}.c").is_file())


def problem_examples(codenet: Path, problem: str, io: dict, cap: int, attempts: int, seed: int,
                     timeout: float, out: Path) -> Counter:
    """Trace one problem's pairs in seeded order; write its kept examples to out (atomically) and return counts."""
    pairs = [(s, i) for s in accepted(codenet, problem) for i in range(len(io["sample_input"]))]
    random.Random(f"{seed}-{problem}").shuffle(pairs)
    kept, counts = [], Counter()
    for sub, i in pairs[:attempts]:
        if len(kept) == cap:
            break
        original = (codenet / "data" / problem / "C" / f"{sub}.c").read_text(errors="replace")
        try:
            source, _ = relayout(original)
        except ValueError:
            counts["unsupported"] += 1
            continue
        tmp = out.with_suffix(f".{os.getpid()}.c")
        tmp.write_text(source)
        try:
            skip = screen(tmp, io["sample_input"][i], io["sample_output"][i])
            result = None if skip else trace(tmp, io["sample_input"][i], timeout, expected=io["sample_output"][i],
                                              max_steps=MAX_STEPS)
        finally:
            tmp.unlink(missing_ok=True)
        counts[skip or result.status] += 1
        if result is None:
            continue
        if result.status != "traced_ok":
            continue
        item = example(source, io["sample_input"][i], result)
        if item is None:
            counts["no_labels"] += 1
            continue
        kept.append({"problem_id": problem, "submission_id": sub, "input": i, **item})
    counts["kept"] = len(kept)
    out.with_suffix(".counts.json").write_text(json.dumps(counts))  # before the rows: a problem counts as done once
    part = out.with_suffix(".part")                                  # its rows exist
    part.write_text("".join(json.dumps(x) + "\n" for x in kept))
    part.replace(out)
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--codenet", type=Path, required=True, help="extracted Project_CodeNet root")
    parser.add_argument("--inputs", type=Path, required=True, help="TRACED's tracer/all_input_output.json")
    parser.add_argument("--split", type=Path, required=True, help="folder with test_problems.txt and valid_problems.txt")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--splits", nargs="+", default=list(SPLITS), choices=list(SPLITS))
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--timeout", type=float, default=30)
    parser.add_argument("--jobs", type=int, default=8)
    args = parser.parse_args()

    io = json.loads(args.inputs.read_text())
    usable = {p for p, v in io.items() if v and v.get("sample_input") and (args.codenet / "data" / p / "C").is_dir()}
    held = {s: set((args.split / f"{s}_problems.txt").read_text().split()) for s in ("test", "valid")}
    members = {"test": held["test"] & usable, "valid": held["valid"] & usable,
               "train": usable - held["test"] - held["valid"]}
    for name in args.splits:
        folder = args.out / name / "problems"
        folder.mkdir(parents=True, exist_ok=True)
        todo = [p for p in sorted(members[name]) if not (folder / f"{p}.jsonl").exists()]
        cap = SPLITS[name]
        with concurrent.futures.ProcessPoolExecutor(args.jobs) as pool:
            futures = [pool.submit(problem_examples, args.codenet, p, io[p], cap, 3 * cap, args.seed, args.timeout,
                                   folder / f"{p}.jsonl") for p in todo]
            for n, future in enumerate(concurrent.futures.as_completed(futures), 1):
                future.result()
                if n % 50 == 0:
                    print(f"{name}: {n}/{len(todo)} problems", flush=True)
        total = Counter()
        with (args.out / f"{name}.jsonl").open("w") as merged:
            for p in sorted(members[name]):
                merged.write((folder / f"{p}.jsonl").read_text())
                total.update(json.loads((folder / f"{p}.counts.json").read_text()))
        total["problems"] = len(members[name])
        (args.out / f"{name}.counts.json").write_text(json.dumps(dict(sorted(total.items())), indent=1))
        print(name, dict(total), flush=True)


if __name__ == "__main__":
    main()
