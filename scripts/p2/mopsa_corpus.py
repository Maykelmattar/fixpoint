#!/usr/bin/env python3
"""Run MOPSA on every program build_tasks used, for its runtime-error proofs.

    scripts/p2/mopsa_corpus.py --programs data/p2/tasks/programs.jsonl --specs data/p2/codenet/specs \\
        --out data/p2/codenet/mopsa --jobs 12

Writes <out>/<problem>/<submission>/checks.json (fixpoint.mopsa.check_facts), or error.txt when MOPSA cannot parse
or analyze the program, and <out>/run.json. Resumable: programs with checks.json are skipped. Pass the output to
build_tasks.py --mopsa-root: a check MOPSA proves safe cannot fail, since MOPSA is sound like Eva.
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


def one(spec: Path, out: Path, timeout: float) -> str:
    if (out / "checks.json").is_file():
        return "cached"
    out.mkdir(parents=True, exist_ok=True)
    (out / "error.txt").unlink(missing_ok=True)
    try:
        checks = mopsa.check_facts(mopsa.run_mopsa(Target.load(spec), out, timeout))
    except (RuntimeError, OSError, ValueError, subprocess.TimeoutExpired) as e:
        (out / "error.txt").write_text(repr(e)[:2000])
        return "failed"
    (out / "checks.json").write_text(json.dumps(checks))
    return "ran"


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
            counts[job.result()] += 1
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
