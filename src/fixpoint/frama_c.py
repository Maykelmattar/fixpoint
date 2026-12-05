"""Run Frama-C analyses on a target and collect their raw outputs.

Two sessions, because they answer different questions:
- eva: RTE annotations, Eva from the entry point, then the fixpoint plugin dumps
  Eva/From/Inout facts and Report writes every property status (proved, unknown, dead).
- wp:  RTE annotations proved by WP, function by function without any calling context.

FRAMAC selects the binary (default: frama-c on PATH). The plugin is built with dune from
frama_c/ against that Frama-C's libraries; FIXPOINT_PLUGIN points at a prebuilt .cmxs instead.
"""

import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from fixpoint.spec import Target

ROOT = Path(__file__).resolve().parents[2]
PLUGIN_DIR = ROOT / "frama_c"


def frama_c() -> str:
    binary = os.environ.get("FRAMAC") or shutil.which("frama-c")
    if binary is None:
        raise FileNotFoundError("frama-c not found: put it on PATH or set FRAMAC")
    return binary


def plugin() -> Path:
    if prebuilt := os.environ.get("FIXPOINT_PLUGIN"):
        return Path(prebuilt)
    # dune must build against the libraries of the frama-c binary that loads the plugin:
    # that binary's install prefix (an opam switch) provides dune, ocaml and lib/.
    prefix = Path(frama_c()).resolve().parent.parent
    env = {
        **os.environ,
        "PATH": f"{prefix / 'bin'}{os.pathsep}{os.environ['PATH']}",
        "OCAMLPATH": str(prefix / "lib"),
    }
    subprocess.run(["dune", "build", "./fixpoint_facts.cmxs"], cwd=PLUGIN_DIR, env=env, check=True)
    return PLUGIN_DIR / "_build" / "default" / "fixpoint_facts.cmxs"


@dataclass
class Run:
    log: Path
    report: Path
    facts: Path | None = None


def _run(args: list[str], log: Path, timeout: float | None) -> None:
    with log.open("w") as out:
        result = subprocess.run([frama_c(), *args], stdout=out, stderr=subprocess.STDOUT, timeout=timeout)
    if result.returncode != 0:
        raise RuntimeError(f"frama-c failed ({result.returncode}), see {log}")


def run_eva(target: Target, out: Path, timeout: float | None = None) -> Run:
    run = Run(log=out / "eva.log", report=out / "eva_report.csv", facts=out / "eva_facts.jsonl")
    # -rte first: every potential runtime error becomes an assertion Eva gives a status to,
    # so the report also lists what Eva proved safe, not only the alarms it could not.
    # -fixpoint-facts belongs to the Eva stage, or the plugin would run Eva too early.
    # -loop prints the Loop plugin's iteration bounds into the log (see facts.loop_bound_facts).
    # -nonterm reads Eva's results and warns about statements no execution gets past
    # (see facts.nonterm_facts).
    _run(
        [
            *target.frama_c_args(),
            f"-load-module={plugin()}",
            "-rte",
            "-loop",
            "-then",
            "-eva",
            *target.eva_args,
            "-fixpoint-facts",
            str(run.facts),
            "-then",
            "-nonterm",
            "-report-csv",
            str(run.report),
        ],
        run.log,
        timeout,
    )
    return run


def run_wp(target: Target, out: Path, jobs: int = os.cpu_count() or 1, timeout: float | None = None) -> Run:
    run = Run(log=out / "wp.log", report=out / "wp_report.csv")
    _run(
        [
            *target.frama_c_args(),
            "-rte",
            "-then",
            "-wp",
            "-wp-prover",
            "alt-ergo,z3",
            "-wp-timeout",
            str(target.wp_timeout),
            "-wp-par",
            str(jobs),
            "-then",
            "-report-csv",
            str(run.report),
        ],
        run.log,
        timeout,
    )
    return run
