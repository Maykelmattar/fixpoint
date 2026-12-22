#!/usr/bin/env -S uv run python
"""Check Eva facts against real runs of CodeNet programs (fixpoint.soundness; docs/soundness.md).

    scripts/p2/soundness.py --manifest data/p2/codenet/manifest.jsonl --facts-root data/p2/codenet/facts \
        --codenet $CODENET --out data/p2/soundness [--jobs N] [--limit K] [--timeout 60] [--max-steps 10000]

For each manifest row with extracted facts (<facts-root>/<problem>/<submission>/facts.jsonl) and a sample input
($CODENET/derived/input_output/data/<problem>/input.txt), runs the program under the K2 tracer and writes
<out>/programs/<problem>/<submission>.json; rows already written are skipped, so the command resumes. Then it
aggregates every program result into <out>/soundness.json and <out>/soundness.md. Exits nonzero on any violation.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from fixpoint import soundness  # noqa: E402


def facts_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check_one(source: str, facts: str, input_path: str, output_path: str, timeout: float, max_steps: int) -> dict:
    expected = Path(output_path).read_text(errors="replace")
    try:
        result = soundness.check_program(Path(source), Path(facts), Path(input_path).read_text(errors="replace"),
                                         expected, timeout=timeout, max_steps=max_steps)
    except Exception as error:  # a broken facts file or tracer crash must not stop the batch
        result = soundness.Result(status="check_error", error=f"{type(error).__name__}: {error}"[:500])
    return {**soundness.as_dict(result), "facts_sha256": facts_hash(Path(facts))}


def report(summary: dict) -> str:
    lines = [
        "# Eva soundness check (E1)",
        "",
        f"- programs: {summary['programs']}, executed: {summary['programs_executed']}, "
        f"with comparisons: {summary['programs_with_comparisons']}",
        f"- run status: {summary['status']}",
        f"- values compared: {summary['values_compared']}, inside Eva's value: {summary['values_passed']}",
        f"- violations: {len(summary['violations'])}",
        f"- possible undefined behavior (violations after an Eva alarm ran; not failures): "
        f"{len(summary['possible_ub'])}",
        f"- not comparable: {summary['not_comparable']}",
        "",
        "| type | facts | singleton | unbounded | exact | median Eva/observed width |",
        "|---|---|---|---|---|---|",
    ]
    for kind, p in summary["precision"].items():
        lines.append(f"| {kind} | {p['facts']} | {p['singleton_share']:.1%} | {p['unbounded_share']:.1%} | "
                     f"{p['exact_share']:.1%} | {p['median_ratio']} |")
    if summary["violations"]:
        lines += ["", "## Violations (first 50)", ""]
        lines += [f"- `{json.dumps(v)}`" for v in summary["violations"][:50]]
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--facts-root", type=Path, required=True)
    parser.add_argument("--codenet", type=Path, default=Path(os.environ["CODENET"]) if os.environ.get("CODENET") else None)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--jobs", type=int, default=os.cpu_count() or 1)
    parser.add_argument("--limit", type=int, help="check at most this many new programs")
    parser.add_argument("--timeout", type=float, default=60)
    parser.add_argument("--max-steps", type=int, default=10000)
    args = parser.parse_args()
    if args.codenet is None:
        parser.error("provide --codenet or set CODENET")

    io_root = args.codenet / "derived" / "input_output" / "data"
    rows = [json.loads(line) for line in args.manifest.read_text().splitlines() if line.strip()]
    todo, skipped = [], {"no_facts": 0, "no_input": 0, "no_output": 0}
    for row in rows:
        facts = args.facts_root / row["problem_id"] / row["submission_id"] / "facts.jsonl"
        sample = io_root / row["problem_id"] / "input.txt"
        out = args.out / "programs" / row["problem_id"] / f"{row['submission_id']}.json"
        if not facts.is_file():
            skipped["no_facts"] += 1
        elif not sample.is_file():
            skipped["no_input"] += 1
        elif not sample.with_name("output.txt").is_file():
            skipped["no_output"] += 1
        elif not out.is_file() or json.loads(out.read_text()).get("facts_sha256") != facts_hash(facts):
            todo.append((row, facts, sample, out))  # new, or its facts were re-extracted since
    if args.limit is not None:
        todo = todo[: args.limit]
    print(f"{len(rows)} rows, {skipped}, {len(todo)} to check with {args.jobs} jobs", flush=True)

    with concurrent.futures.ProcessPoolExecutor(max_workers=args.jobs) as pool:
        futures = {
            pool.submit(check_one, row["path"], str(facts), str(sample), str(sample.with_name("output.txt")),
                        args.timeout, args.max_steps): out
            for row, facts, sample, out in todo
        }
        for k, future in enumerate(concurrent.futures.as_completed(futures), 1):
            out = futures[future]
            out.parent.mkdir(parents=True, exist_ok=True)
            tmp = out.with_suffix(".tmp")
            tmp.write_text(json.dumps(future.result()))
            tmp.replace(out)
            if k % 200 == 0:
                print(f"{k}/{len(futures)}", flush=True)

    results = {}
    for row in rows:  # only this manifest's programs, not leftovers of earlier runs
        path = args.out / "programs" / row["problem_id"] / f"{row['submission_id']}.json"
        if path.is_file():
            results[f"{row['problem_id']}/{row['submission_id']}"] = json.loads(path.read_text())
    summary = {**soundness.summarize(results), "skipped_rows": skipped}
    (args.out / "soundness.json").write_text(json.dumps(summary, indent=2) + "\n")
    (args.out / "soundness.md").write_text(report(summary))
    print(report(summary))
    if summary["violations"]:
        raise SystemExit(f"{len(summary['violations'])} violation(s); see {args.out / 'soundness.json'}")


if __name__ == "__main__":
    main()
