#!/usr/bin/env python3
"""Run MOPSA on every program build_tasks used, for its runtime-error proofs.

    scripts/p2/mopsa_corpus.py --programs data/p2/tasks/programs.jsonl --specs data/p2/codenet/specs \\
        --out data/p2/codenet/mopsa --jobs 12

Writes <out>/<problem>/<submission>/checks.json (fixpoint.mopsa.check_facts) for a sound run; unsound.json (MOPSA's
assumptions, no checks) when MOPSA chose to analyse part of the program unsoundly; error.txt when MOPSA cannot parse
or analyze it; and <out>/run.json, with the states of all programs. Resumable: programs with a result are skipped.
Pass the output to build_tasks.py --mopsa-root: a check a sound run proves safe cannot fail.
"""

import argparse
import concurrent.futures
import json
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from fixpoint import mopsa  # noqa: E402
from fixpoint.spec import Target  # noqa: E402


def one(spec: Path, out: Path, timeout: float) -> tuple[str, bool]:
    """(state, ran): state is sound (checks.json), unsound (unsound.json: MOPSA's assumptions, no checks) or failed
    (error.txt); ran is False when an earlier run's result was reused."""
    checks_file, unsound_file = out / "checks.json", out / "unsound.json"
    if unsound_file.is_file():
        return "unsound", False
    if checks_file.is_file():
        # Results from before assumptions were read: re-checked against the report.
        if found := mopsa.assumptions(out / "mopsa.json"):
            unsound_file.write_text(json.dumps(found))
            checks_file.unlink()
            return "unsound", False
        return "sound", False
    out.mkdir(parents=True, exist_ok=True)
    (out / "error.txt").unlink(missing_ok=True)
    try:
        report = mopsa.run_mopsa(Target.load(spec), out, timeout)
        found, checks = mopsa.assumptions(report), mopsa.check_facts(report)
    except (RuntimeError, OSError, ValueError, subprocess.TimeoutExpired) as e:
        (out / "error.txt").write_text(repr(e)[:2000])
        return "failed", True
    target, text = (unsound_file, json.dumps(found)) if found else (checks_file, json.dumps(checks))
    tmp = target.with_suffix(".tmp")  # a run killed mid-write leaves no partial result behind
    tmp.write_text(text)
    tmp.replace(target)
    return ("unsound" if found else "sound"), True


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--programs", type=Path, required=True, help="programs.jsonl of build_tasks.py")
    parser.add_argument("--specs", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--timeout", type=float, default=60)
    parser.add_argument("--jobs", type=int, default=8)
    args = parser.parse_args()
    rows = [json.loads(line) for line in args.programs.read_text().splitlines() if line.strip()]
    rows = [r for r in rows if r["status"] == "ok"]
    counts: Counter[str] = Counter()
    start = time.time()
    with concurrent.futures.ProcessPoolExecutor(args.jobs) as pool:
        jobs = [pool.submit(one, args.specs / r["problem_id"] / f"{r['submission_id']}.yaml",
                            args.out / r["problem_id"] / r["submission_id"], args.timeout) for r in rows]
        for i, job in enumerate(jobs, 1):
            state, ran = job.result()
            counts[state] += 1
            counts["ran_now"] += ran
            if i % 5000 == 0:
                print(f"{i}/{len(rows)} {dict(counts)} {time.time() - start:.0f}s", flush=True)
    # The opam switch that holds mopsa-c records the installed package as .opam-switch/packages/mopsa.<version>.
    switch = Path(mopsa.mopsa()).resolve().parents[1] / ".opam-switch/packages"
    versions = sorted(p.name.split(".", 1)[1] for p in switch.glob("mopsa.*"))
    (args.out / "run.json").write_text(json.dumps({
        "version": versions[-1] if versions else None, "timeout": args.timeout,
        "programs": len(rows), **counts}, indent=2) + "\n")
    print(dict(counts), flush=True)


if __name__ == "__main__":
    main()
