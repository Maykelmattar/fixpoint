#!/usr/bin/env python3
"""Measure the dependence plugin (frama_c/pdg) on a sample of the Phase 2 programs, or all of them (--all, which
ignores --n and --seed): coverage and cost.

    scripts/p3/pdg_probe.py --corpus data/p2/codenet --n 200 --jobs 3 --out <dir>
    scripts/p3/pdg_probe.py --corpus data/p2/codenet --all --jobs 3 --out data/p3/pdg   # the labels' corpus run

Each program is analysed as Phase 2 analysed it (`fixpoint.frama_c.run_eva`'s parsing options, -rte, then Eva with
the spec's options), with Frama-C's PDG dumped by frama_c/pdg instead of the Phase 2 facts. Only statements of the
program's own source count; Frama-C's libc does not. Dependencies are counted between distinct lines, the way a
line-level pairwise label would see them. `prog_data` is `data` without the dependencies through libc's state.
Writes <out>/<problem>/<submission>.jsonl, and prints a JSON summary.
"""

import argparse
import concurrent.futures
import json
import random
import statistics
import subprocess
import time
from pathlib import Path

from fixpoint.frama_c import frama_c
from fixpoint.spec import Target

ROOT = Path(__file__).resolve().parents[2]
PLUGIN = ROOT / "frama_c/_build/default/pdg/fixpoint_pdg.cmxs"


def run(spec: str, out: str, timeout: float) -> dict:
    target = Target.load(Path(spec))
    facts = Path(out)
    facts.parent.mkdir(parents=True, exist_ok=True)
    start = time.monotonic()
    command = [frama_c(), *target.frama_c_args(), f"-load-module={PLUGIN}", "-rte", "-then", "-eva",
               *target.eva_args, "-fixpoint-pdg", str(facts)]
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return {"spec": spec, "error": "timeout", "seconds": timeout}
    seconds = time.monotonic() - start
    if result.returncode != 0 or not facts.is_file():
        return {"spec": spec, "error": (result.stdout + result.stderr).strip().splitlines()[-1:], "seconds": seconds}
    own = {source.name for source in target.sources}
    rows = [json.loads(line) for line in facts.read_text().splitlines()]
    deps = [r for r in rows if r["fact"] == "dependence" and Path(r["file"]).name in own]
    lines = {r["line"] for r in deps}
    pairs = {kind: {(r["line"], line) for r in deps for _, line in r[kind] if line != r["line"]}
             for kind in ("data", "prog_data", "ctrl", "addr")}
    return {"spec": spec, "error": None, "seconds": seconds, "lines": len(lines),
            "unavailable": sum(r["fact"] == "pdg_unavailable" for r in rows),
            **{f"{kind}_pairs": len(p) for kind, p in pairs.items()},
            **{f"lines_with_{kind}": len({a for a, _ in p}) for kind, p in pairs.items()}}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--corpus", type=Path, required=True, help="the Phase 2 corpus (specs/ and facts/)")
    parser.add_argument("--n", type=int, default=200)
    parser.add_argument("--all", action="store_true", help="every program with facts, not a sample of --n")
    parser.add_argument("--jobs", type=int, default=3)
    parser.add_argument("--timeout", type=float, default=120)  # Phase 2's (configs/p2_codenet.yaml)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    # Programs whose Phase 2 Eva run produced facts, so the sample is of the corpus the encoder data comes from.
    done = sorted(p.parent for p in (args.corpus / "facts").glob("*/*/facts.jsonl"))
    sample = done if args.all else random.Random(args.seed).sample(done, args.n)
    results = []
    with concurrent.futures.ProcessPoolExecutor(args.jobs) as pool:
        futures = [pool.submit(run, str(args.corpus / "specs" / d.parent.name / f"{d.name}.yaml"),
                               str(args.out / d.parent.name / f"{d.name}.jsonl"), args.timeout) for d in sample]
        results = [f.result() for f in futures]
    (args.out / "results.jsonl").write_text("".join(json.dumps(r) + "\n" for r in results))
    ok = [r for r in results if r["error"] is None]
    lines = sum(r["lines"] for r in ok)

    def median(key):
        return statistics.median(r[key] for r in ok) if ok else None

    summary = {"programs": len(results), "ok": len(ok), "timeouts": sum(r["error"] == "timeout" for r in results),
               "failed": sum(r["error"] not in (None, "timeout") for r in results),
               "pdg_unavailable_functions": sum(r["unavailable"] for r in ok),
               "seconds_median": median("seconds"), "lines": lines}
    for kind in ("data", "prog_data", "ctrl", "addr"):
        summary[f"{kind}_pairs"] = sum(r[f"{kind}_pairs"] for r in ok)
        summary[f"share_of_lines_with_{kind}"] = round(sum(r[f"lines_with_{kind}"] for r in ok) / max(lines, 1), 3)
        summary[f"{kind}_pairs_median_per_program"] = median(f"{kind}_pairs")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
