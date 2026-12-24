"""MOPSA as a second, independent abstract interpreter.

`mopsa-c -format=json -show-safe-checks` lists every check MOPSA considered (overflow, memory
access, division by zero, shift, pointer comparison) with its verdict: safe, warning or error.
MOPSA is sound like Eva, so a check it proves safe never fails either; facts.collect keeps
them as `check` facts and the tasks use them where Eva could not decide.

MOPSA selects the binary (default: mopsa-c on PATH). Frama-C-specific stubs and libc sources
of the target are skipped: MOPSA has its own libc stubs. 32-bit targets (machdep x86_32) are
analysed for i686 like Eva does, which needs the system's 32-bit C headers (libc6-dev-i386).
"""

import json
import os
import shutil
import signal
import subprocess
from pathlib import Path

from fixpoint.spec import Target

# MOPSA check titles -> the RTE alarm kinds they cover.
RTE_KINDS = {
    "Invalid memory access": ("mem_access", "index_bound"),
    "Integer overflow": ("signed_overflow", "unsigned_overflow"),
    "Division by zero": ("division_by_zero",),
    "Invalid shift": ("shift",),
    "Invalid pointer comparison": ("pointer_comparison",),
}
TRIPLES = {"x86_32": "i686-pc-linux-gnu", "gcc_x86_32": "i686-pc-linux-gnu"}


def mopsa() -> str:
    binary = os.environ.get("MOPSA") or shutil.which("mopsa-c")
    if binary is None:
        raise FileNotFoundError("mopsa-c not found: put it on PATH or set MOPSA")
    return binary


def run_group(args: list[str], stdout, timeout: float | None) -> int:
    """Run args in its own process group, and on timeout kill the whole group. mopsa-c is a shell wrapper around
    mopsa.exe, so subprocess.run's timeout killed only the wrapper and left mopsa.exe running. Over a corpus run
    those orphans filled memory, and the OOM killer took other programs."""
    proc = subprocess.Popen(args, stdout=stdout, stderr=subprocess.STDOUT, start_new_session=True)
    try:
        return proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid, signal.SIGKILL)
        proc.wait()
        raise
    except BaseException:
        os.killpg(proc.pid, signal.SIGKILL)
        raise


def run_mopsa(target: Target, out: Path, timeout: float | None = None) -> Path:
    report, log = out / "mopsa.json", out / "mopsa.log"
    args = [mopsa(), "-format=json", "-show-safe-checks", f"-output={report}", f"-c-entry={target.main}"]
    if triple := TRIPLES.get(target.machdep):
        args.append(f"-target-triple={triple}")
    for flag in target.cpp_args:
        # Preprocessor-only flags such as -CC are rejected by MOPSA's Clang front-end.
        if flag.startswith("-I"):
            args += ["-I", flag[2:]]
        elif flag.startswith(("-D", "-U", "-include", "-std")):
            args.append(f"-ccopt={flag}")
    args += [str(source) for source in target.sources if ".frama-c" not in source.parts]
    # mopsa-c writes the report without truncating it: a shorter report would keep the tail of an older one.
    report.unlink(missing_ok=True)
    with log.open("w") as f:
        run_group(args, f, timeout)
    # mopsa-c exits non-zero whenever it reports an alarm; the report says whether it ran.
    if not report.exists() or not json.loads(report.read_text()).get("success"):
        raise RuntimeError(f"mopsa-c failed, see {log}")
    return report


def assumptions(report: Path) -> list:
    """Where MOPSA chose to analyse unsoundly (an ignored scanf format, its qsort stub, an undefined function's side
    effects...). A run with any assumption proves nothing: its safe checks may be wrong."""
    return json.loads(report.read_text()).get("assumptions") or []


def check_facts(report: Path) -> list[dict]:
    facts = []
    for check in json.loads(report.read_text()).get("checks", []):
        if check["title"] not in RTE_KINDS:
            continue
        start = check["range"]["start"]
        facts.append({
            "tool": "mopsa",
            "kind": "check",
            "function": None,  # filled from Eva's statements by facts.collect
            "file": start["file"],
            "line": start["line"],
            "check": check["title"],
            "rte_kinds": list(RTE_KINDS[check["title"]]),
            "status": check["kind"],
            "message": check.get("messages", "")[:300],
        })
    return facts
