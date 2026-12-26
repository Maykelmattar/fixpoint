#!/usr/bin/env python3
"""Measure `local_safety` from WP + RTE on a sample of the Phase 2 programs: coverage, cost, and how it relates to Eva.

    scripts/p3/wp_probe.py --corpus data/p2/codenet --n 200 --jobs 3 --out <dir>

Phase 2 ran Eva only on CodeNet (configs/p2_codenet.yaml: `wp: false`). Each sampled program is run as
`fixpoint.frama_c.run_wp` runs a target: the spec's parsing options, -rte, then WP with Alt-Ergo and Z3 at the
spec's per-goal timeout, one prover process at a time. WP proves each function's runtime checks without any calling
context: a check it proves holds whatever the arguments and global state, which is `local_safety`.

WP's statuses are `valid` (proved outright) and `valid_under_hypotheses` (`partial`: proved assuming the function's
other annotations, typically other runtime checks WP could not prove). `fixpoint.tasks` asks `local_safety` only of
`valid` and `unknown` checks.

A line can hold the same check more than once (same function, line, kind and predicate), with different statuses. The
join counts each such check once, at its weakest status for either tool; `wp_rows` counts WP's rows, which is the unit
of `fixpoint.tasks`.

Each runtime check of the program's own source is joined with Eva's status for the same check (function, line, kind
and predicate) from the Phase 2 facts:
- Eva `valid`, WP `valid` or `partial`: safe in any context;
- Eva `valid`, WP other: Eva proves it in the program's calling context and WP does not prove it alone. That is
  either context dependence, what `local_safety` adds, or WP's own weakness (no loop invariants, goal timeouts); the
  probe does not separate the two, and counts the checks of `main` apart;
- Eva other, WP `valid` or `partial`: WP proves what Eva could not;
- neither.
Writes <out>/<problem>/<submission>/wp_report.csv and the log, <out>/results.jsonl, and prints a JSON summary.
`--rejoin` redoes only the join from a finished run's output.
"""

import argparse
import collections
import concurrent.futures
import json
import random
import statistics
import time
from pathlib import Path

from fixpoint.facts import report_facts
from fixpoint.frama_c import run_wp
from fixpoint.spec import Target
from fixpoint.tasks import RUNTIME_CHECKS


def key(fact: dict) -> tuple:
    return fact["function"], Path(fact["file"]).name, fact["line"], fact["property_kind"], fact["property"]


def rank(status: str) -> int:
    return {"valid": 2, "valid_under_hypotheses": 1}.get(status, 0)


def weakest(facts) -> tuple[dict, collections.Counter]:
    """Each check's weakest status, and the row count of each status. A line can hold the same check more than once,
    with different statuses (a macro expanded twice, a repeated expression): the check counts once, at its weakest."""
    checks, rows = {}, collections.Counter()
    for f in facts:
        rows[f["status"]] += 1
        k = key(f)
        if k not in checks or rank(f["status"]) < rank(checks[k]):
            checks[k] = f["status"]
    return checks, rows


def join(target: Target, report: Path, facts: str) -> dict:
    own = {source.name for source in target.sources}
    wp, wp_rows = weakest(f for f in report_facts(report, "wp") if f["property_kind"] in RUNTIME_CHECKS
                          and f["line"] is not None and Path(f["file"]).name in own)
    eva_facts = (json.loads(line) for line in Path(facts).read_text().splitlines())
    eva, _ = weakest(f for f in eva_facts if f.get("tool") == "eva" and f.get("kind") == "property"
                     and f["property_kind"] in RUNTIME_CHECKS)
    joint = collections.Counter()
    for k, status in wp.items():
        if k not in eva:
            joint["wp_only_check"] += 1
            continue
        wp_class = {"valid": "valid", "valid_under_hypotheses": "partial"}.get(status, "other")
        joint[f"eva_{'valid' if eva[k] == 'valid' else 'other'}__wp_{wp_class}"] += 1
        if eva[k] == "valid" and wp_class == "other" and k[0] == "main":
            joint["eva_valid__wp_other_in_main"] += 1
    return {"checks": len(wp), "wp_rows": sum(wp_rows.values()), "wp_status": dict(collections.Counter(wp.values())),
            "wp_row_status": dict(wp_rows), "joint": dict(joint),
            "eva_checks_not_in_wp": dict(collections.Counter(k[3] for k in set(eva) - set(wp))),
            "functions_with_wp_valid": len({k[0] for k, s in wp.items() if s == "valid"})}


def run(spec: str, facts: str, out: str, timeout: float) -> dict:
    target = Target.load(Path(spec))
    folder = Path(out)
    folder.mkdir(parents=True, exist_ok=True)
    start = time.monotonic()
    try:
        result = run_wp(target, folder, jobs=1, timeout=timeout)
    except Exception as error:  # a timeout or a Frama-C failure: recorded, not fatal
        kind = "timeout" if "Timeout" in type(error).__name__ else "failed"
        return {"spec": spec, "error": kind, "seconds": time.monotonic() - start}
    return {"spec": spec, "error": None, "seconds": time.monotonic() - start, **join(target, result.report, facts)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--corpus", type=Path, required=True, help="the Phase 2 corpus (specs/ and facts/)")
    parser.add_argument("--n", type=int, default=200)
    parser.add_argument("--jobs", type=int, default=3)
    parser.add_argument("--timeout", type=float, default=600, help="seconds per program")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--rejoin", action="store_true",
                        help="redo only the join, from <out>/results.jsonl and the WP reports already written")
    args = parser.parse_args()
    if args.rejoin:
        results = [json.loads(line) for line in (args.out / "results.jsonl").read_text().splitlines()]
        for r in results:
            if r["error"] is None:
                spec = Path(r["spec"])
                folder = args.out / spec.parent.name / spec.stem
                facts = args.corpus / "facts" / spec.parent.name / spec.stem / "facts.jsonl"
                r.update(join(Target.load(spec), folder / "wp_report.csv", str(facts)))
    else:
        done = sorted(p.parent for p in (args.corpus / "facts").glob("*/*/facts.jsonl"))
        sample = random.Random(args.seed).sample(done, args.n)
        with concurrent.futures.ProcessPoolExecutor(args.jobs) as pool:
            futures = [pool.submit(run, str(args.corpus / "specs" / d.parent.name / f"{d.name}.yaml"),
                                   str(d / "facts.jsonl"), str(args.out / d.parent.name / d.name), args.timeout)
                       for d in sample]
            results = [f.result() for f in futures]
    (args.out / "results.jsonl").write_text("".join(json.dumps(r) + "\n" for r in results))
    ok = [r for r in results if r["error"] is None]

    def total(field):
        return dict(sum((collections.Counter(r[field]) for r in ok), collections.Counter()))
    status = total("wp_status")
    joint = sum((collections.Counter(r["joint"]) for r in ok), collections.Counter())
    seconds = [r["seconds"] for r in ok]
    summary = {
        "programs": len(results), "ok": len(ok),
        "timeouts": sum(r["error"] == "timeout" for r in results),
        "failed": sum(r["error"] == "failed" for r in results),
        "seconds_median": statistics.median(seconds) if ok else None,
        "seconds_mean": statistics.mean(seconds) if ok else None,
        "seconds_max": max(seconds) if ok else None,
        "seconds_mean_all": statistics.mean(r["seconds"] for r in results),
        "checks": sum(r["checks"] for r in ok), "wp_status": status, "joint": dict(joint),
        "wp_rows": sum(r["wp_rows"] for r in ok), "wp_row_status": total("wp_row_status"),
        "eva_checks_not_in_wp": total("eva_checks_not_in_wp"),
        "programs_with_context_only_check": sum(r["joint"].get("eva_valid__wp_other", 0) > 0 for r in ok),
        "programs_with_wp_proof": sum(r["wp_status"].get("valid", 0) + r["wp_status"].get("valid_under_hypotheses", 0)
                                      > 0 for r in ok),
    }
    (args.out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
