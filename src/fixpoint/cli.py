"""Command line.

    fixpoint extract <target.yaml>... [--out DIR] [--tools eva,wp] [--jobs N] [--timeout S]
        Runs the analyses on each target and writes, under DIR/<name> (default out/<name>):
        the raw tool outputs, facts.jsonl (normalized facts) and summary.json.
    fixpoint tasks <facts.jsonl>... [--out tasks/tasks.jsonl] [--max-per-family N] [--balance MAX_SHARE]
        Turns facts into question/answer tasks (see fixpoint.tasks).
    fixpoint import-oscs <project dir>... [--out targets/oscs]
        Writes one target spec per analysis target of open-source-case-studies projects.
"""

import argparse
import json
import os
from pathlib import Path

from collections import Counter

from fixpoint import facts, frama_c, mopsa, oscs, tasks
from fixpoint.spec import Target

TOOLS = ("eva", "wp")  # also available: mopsa


def extract_one(path: Path, out_root: Path, tools: list[str], jobs: int, timeout: float | None) -> dict:
    target = Target.load(path)
    out = out_root / target.name
    out.mkdir(parents=True, exist_ok=True)
    plugin_facts, reports, errors, extra = None, {}, {}, []
    if "eva" in tools:
        run = frama_c.run_eva(target, out, timeout)
        plugin_facts, reports["eva"] = run.facts, run.report
        extra += facts.loop_bound_facts(run.log) + facts.nonterm_facts(run.log)
    if "wp" in tools:
        # WP aborts on some C features (e.g. "unimplemented feature"); Eva's facts still stand.
        try:
            reports["wp"] = frama_c.run_wp(target, out, jobs, timeout).report
        except Exception as error:
            if "eva" not in tools:
                raise
            errors["wp"] = str(error)
    if "mopsa" in tools:
        try:
            extra += mopsa.check_facts(mopsa.run_mopsa(target, out, timeout))
        except Exception as error:
            errors["mopsa"] = str(error)
    collected = facts.collect(target.name, target.sources, plugin_facts, reports, extra)
    facts.write(collected, out / "facts.jsonl")
    summary = {"target": target.name, "main": target.main, "out": str(out), **facts.summary(collected)}
    if errors:
        summary["errors"] = errors
    tmp = out / "summary.json.tmp"  # written last and atomically: batch runners treat it as "done"
    tmp.write_text(json.dumps(summary, indent=2))
    tmp.replace(out / "summary.json")
    return summary


def extract(args: argparse.Namespace) -> None:
    failed = []
    for path in args.targets:
        try:
            summary = extract_one(path, args.out, args.tools, args.jobs, args.timeout)
        except Exception as error:  # one broken target should not stop a batch
            failed.append(str(path))
            print(f"FAILED {path}: {error}", flush=True)
            continue
        if len(args.targets) == 1:
            print(json.dumps(summary, indent=2))
        else:
            print(f"ok {summary['target']}: {summary['facts']} facts {summary['by_kind']}", flush=True)
    if failed:
        raise SystemExit(f"{len(failed)} target(s) failed: {', '.join(failed)}")


def _max_share(value: str) -> float:
    share = float(value)
    if not 0 < share < 1:
        raise argparse.ArgumentTypeError("MAX_SHARE must be strictly between 0 and 1")
    return share


def make_tasks(args: argparse.Namespace) -> None:
    report = {}
    generated = tasks.generate(
        args.facts, args.max_per_family, args.max_lines, args.seed, max_share=args.balance, balance_report=report
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    facts.write(generated, args.out)
    if args.balance is not None:
        args.out.with_suffix(".balance.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    counts = Counter((item["family"], item["certain"]) for item in generated)
    print(json.dumps({"tasks": len(generated), "out": str(args.out),
                      "by_family": {f"{family}{'' if certain else ' (uncertain)'}": n
                                    for (family, certain), n in sorted(counts.items())}}, indent=2))


def import_oscs(args: argparse.Namespace) -> None:
    for path in oscs.import_projects(args.projects, args.out):
        print(path)


def main() -> None:
    parser = argparse.ArgumentParser(prog="fixpoint")
    commands = parser.add_subparsers(required=True)

    extract_parser = commands.add_parser("extract", help="run the analyses on targets and collect facts")
    extract_parser.add_argument("targets", type=Path, nargs="+")
    extract_parser.add_argument("--out", type=Path, default=Path("out"))
    extract_parser.add_argument(
        "--tools", type=lambda s: s.split(","), default=list(TOOLS),
        help=f"comma-separated, default {','.join(TOOLS)}; add mopsa for MOPSA's checks (MOPSA=path to mopsa-c)"
    )
    extract_parser.add_argument("--jobs", type=int, default=os.cpu_count() or 1, help="parallel WP provers")
    extract_parser.add_argument("--timeout", type=float, help="seconds allowed per Frama-C run")
    extract_parser.set_defaults(run=extract)

    tasks_parser = commands.add_parser("tasks", help="turn facts into question/answer tasks")
    tasks_parser.add_argument("facts", type=Path, nargs="+", help="facts.jsonl files")
    tasks_parser.add_argument("--out", type=Path, default=Path("tasks/tasks.jsonl"))
    tasks_parser.add_argument("--max-per-family", type=int, default=50, help="per target")
    tasks_parser.add_argument("--max-lines", type=int, default=500, help="show whole files up to this length")
    tasks_parser.add_argument("--seed", type=int, default=0)
    tasks_parser.add_argument(
        "--balance", type=_max_share, metavar="MAX_SHARE",
        help="cap each answer's share per yes/no or pair family across targets (0 < MAX_SHARE < 1, default off)",
    )
    tasks_parser.set_defaults(run=make_tasks)

    import_parser = commands.add_parser("import-oscs", help="write target specs for OSCS projects")
    import_parser.add_argument("projects", type=Path, nargs="+")
    import_parser.add_argument("--out", type=Path, default=Path("targets/oscs"))
    import_parser.set_defaults(run=import_oscs)

    args = parser.parse_args()
    args.run(args)


if __name__ == "__main__":
    main()
