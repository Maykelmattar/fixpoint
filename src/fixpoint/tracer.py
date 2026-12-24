"""Trace a trusted C submission. Run with uv run python -m fixpoint.tracer FILE < input."""

import argparse
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
from dataclasses import asdict, dataclass, field
from functools import partial
from pathlib import Path

HERE = Path(__file__).resolve().parent
# -fpermissive: GCC 14+ rejects implicit declarations that the older GCC TRACED used accepted;
# many CodeNet C submissions omit their #includes.
GCC = ["gcc", "-O0", "-g", "-std=c99", "-fpermissive", "--coverage", "program.c"]
GDB = ["gdb", "-nx", "-batch", "-iex", "set debuginfod enabled off", "./program", "-x", str(HERE / "_trace_gdb.py")]


@dataclass
class Trace:
    """Parallel arrays hold pre-line snapshots. Branch counts follow gcov edge order per line.

    `calls` numbers the call each step belongs to, in order of entry; `declared` gives the declaration line of each
    variable in `values`. `line_coverage` holds gcov's execution count
    for every line with code (a line without code is absent).

    Status "truncated": the run reached max_steps, so the arrays hold its first max_steps steps. It has no exit code,
    partial stdout, no output check and no branch coverage, and a line missing from it may still run later.
    Other failed statuses may hold partial steps for diagnostics only: select traces by status, not by lines.
    """

    status: str = "runtime_error"
    lines: list[int] = field(default_factory=list)
    functions: list[str] = field(default_factory=list)
    values: list[dict[str, object]] = field(default_factory=list)
    categories: list[dict[str, str]] = field(default_factory=list)
    calls: list[int] = field(default_factory=list)
    declared: list[dict[str, int]] = field(default_factory=list)
    branch_coverage: dict[int, list[int]] = field(default_factory=dict)
    line_coverage: dict[int, int] = field(default_factory=dict)
    exit_code: int | None = None
    stdout: str = ""
    matched: bool | None = None
    backend: str = "gdb"
    error: str = ""


def _run(
    work: Path,
    deadline: float,
    max_steps: int,
    args: list[str],
    *,
    check: bool = True,
) -> subprocess.CompletedProcess:
    """Bound compiler, debugger and submission together, including child processes."""
    env = dict(os.environ, STEP_LIMIT=str(max_steps), LC_ALL="C", DEBUGINFOD_URLS="")
    with subprocess.Popen(
        args,
        cwd=work,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        start_new_session=True,
    ) as proc:
        try:
            output, err = proc.communicate(timeout=deadline - time.monotonic())
        except subprocess.TimeoutExpired:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass  # exited just as the deadline passed
            raise
        if check and proc.returncode:
            raise subprocess.CalledProcessError(proc.returncode, args, output, err)
        return subprocess.CompletedProcess(args, proc.returncode, output, err)


def _gcov(output: bytes) -> tuple[dict[int, list[int]], dict[int, int]]:
    branches, lines = {}, {}
    for file in json.loads(output)["files"]:
        if file["file"] != "program.c":
            continue
        for row in file["lines"]:
            # gcov lists a line once per function placed on it: sum them.
            lines[row["line_number"]] = lines.get(row["line_number"], 0) + row["count"]
            if row["branches"]:
                branches.setdefault(row["line_number"], []).extend(edge["count"] for edge in row["branches"])
    return branches, lines


def _collect(work: Path, result: Trace, expected: str | None) -> None:
    if (work / "stdout").exists():
        result.stdout = (work / "stdout").read_bytes().decode(errors="replace")
    if (work / "steps").exists():
        with (work / "steps").open() as steps:
            for step in steps:
                if not step.endswith("\n"):
                    break
                line, name, values, categories, call, declared = json.loads(step)
                result.calls.append(call)
                result.declared.append({k: int(v) for k, v in declared.items()})
                result.lines.append(line)
                result.functions.append(name)
                result.values.append(values)
                result.categories.append(categories)
    if (work / "limit").exists():
        result.status, result.error, result.exit_code = "truncated", "step limit", None
    if result.status in ("timeout", "truncated") or result.error:
        return
    if result.exit_code != 0 or not result.lines:
        result.error = f"exit code {result.exit_code}" if result.exit_code else "no source lines recorded"
        return
    if expected is not None:

        def normal(text: str) -> str:
            return text.replace("\r\n", "\n").removesuffix("\n")

        result.matched = normal(result.stdout) == normal(expected)
    result.status = "output_mismatch" if result.matched is False else "traced_ok"


def trace(source: Path, stdin: str, timeout: float, *, expected: str | None = None, max_steps: int = 10000) -> Trace:
    """Compile and run once under a shared wall-clock budget. No isolation from untrusted code."""
    deadline = time.monotonic() + timeout
    result = Trace()
    with tempfile.TemporaryDirectory() as directory:
        work = Path(directory)
        (work / "program.c").write_bytes(source.read_bytes())
        (work / "stdin").write_bytes(stdin.encode())

        run = partial(_run, work, deadline, max_steps)
        try:
            compile_result = run([*GCC, "-no-pie", "-lm", "-o", "program"], check=False)
            if compile_result.returncode:
                return Trace(status="compile_fail", error=compile_result.stderr.decode(errors="replace"))
            debugger = run(GDB, check=False)
            if b"ptrace: Operation not permitted" in debugger.stderr:
                result.error = "GDB could not start the inferior (ptrace: Operation not permitted)"
            elif (work / "exit").exists():
                result.exit_code = int((work / "exit").read_text())
            elif (work / "signal").exists():
                result.error = (work / "signal").read_text()
                result.exit_code = -getattr(signal, result.error, 0) or None
            else:
                result.error = debugger.stderr.decode(errors="replace") or "GDB did not report program exit"
            if result.exit_code == 0:
                if (work / "program.gcda").exists():
                    gcov = run(["gcov", "-b", "-t", "-j", "program.c"]).stdout
                    result.branch_coverage, result.line_coverage = _gcov(gcov)
                else:
                    result.error = "missing coverage counters"
        except subprocess.TimeoutExpired:
            result.status, result.error = "timeout", "wall clock"
        except subprocess.CalledProcessError as error:
            result.error = error.stderr.decode(errors="replace") or str(error)
        _collect(work, result, expected)
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--stdin", help="literal input (default reads standard input)")
    parser.add_argument("--expected", help="literal expected output")
    parser.add_argument("--timeout", type=float, default=60)  # long enough that the step cap, not speed, ends runs
    parser.add_argument("--max-steps", type=int, default=10000)
    args = parser.parse_args()
    stdin = sys.stdin.read() if args.stdin is None else args.stdin
    print(json.dumps(asdict(trace(args.source, stdin, args.timeout, expected=args.expected, max_steps=args.max_steps))))


if __name__ == "__main__":
    main()
