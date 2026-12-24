#!/usr/bin/env python3
"""Compare MOPSA's runtime checks with Eva's alarms, per (file, line, RTE kind), on the programs build_tasks used.

    scripts/p2/mopsa_compare.py --programs data/p2/tasks/programs.jsonl --facts-root data/p2/codenet/facts \\
        --mopsa-root data/p2/codenet/mopsa --out data/p2/codenet/mopsa/compare.json

Only sound MOPSA runs are compared (checks.json; unsound.json holds a run's assumptions). Both analyzers are then
sound, so neither can prove safe what fails on a real execution. Lines where Eva proves a check
valid and MOPSA reports an error of that kind are listed with MOPSA's messages, for inspection. On the full corpus
(2026-12-24: 81 alarms, of 139 before unsound runs were left out), none was a contradiction (docs/decisions/2026-12-24-mopsa-second-analyzer.md):
- another check of the kind on the line, such as the other bound or another index of the access;
- a conversion MOPSA counts as overflow, which C does not make undefined;
- a MOPSA error in a context MOPSA cannot rule out, which Eva shows unreachable.
build_tasks only uses the other direction: a check proved when every MOPSA check of its kind on the line is safe.
"""

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path


def compare(facts: list[dict], checks: list[dict]) -> tuple[Counter, list[dict]]:
    mopsa, errors = defaultdict(set), defaultdict(list)
    for check in checks:
        for kind in check["rte_kinds"]:
            mopsa[(Path(check["file"]).name, check["line"], kind)].add(check["status"])
            if check["status"] == "error":
                errors[(Path(check["file"]).name, check["line"], kind)].append(check["message"])
    counts: Counter = Counter()
    conflicts = []
    for fact in facts:
        if fact["kind"] != "property" or fact.get("tool") != "eva" or fact["status"] not in ("valid", "unknown"):
            continue
        where = (Path(fact["file"]).name, fact["line"], fact["property_kind"])
        verdicts = mopsa.get(where, set())
        mopsa_says = ("none" if not verdicts else "safe" if verdicts == {"safe"} else
                      "error" if "error" in verdicts else "warning")
        counts[f"eva_{fact['status']}", f"mopsa_{mopsa_says}"] += 1
        if fact["status"] == "valid" and mopsa_says == "error":
            conflicts.append({"file": fact["file"], "line": fact["line"], "kind": fact["property_kind"],
                              "property": fact["property"], "mopsa_errors": errors[where][:3]})
    return counts, conflicts


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--programs", type=Path, required=True)
    parser.add_argument("--facts-root", type=Path, required=True)
    parser.add_argument("--mopsa-root", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    total: Counter = Counter()
    conflicts, programs = [], Counter()
    for line in args.programs.read_text().splitlines():
        row = json.loads(line)
        if row["status"] != "ok":
            continue
        folder = Path(row["problem_id"]) / row["submission_id"]
        checks = args.mopsa_root / folder / "checks.json"
        if not checks.is_file():
            programs["no_mopsa"] += 1
            continue
        programs["compared"] += 1
        facts = [json.loads(x) for x in (args.facts_root / folder / "facts.jsonl").read_text().splitlines()]
        counts, found = compare(facts, json.loads(checks.read_text()))
        total.update(counts)
        conflicts += [{"program": str(folder), **c} for c in found]
    result = {"programs": dict(programs), "alarms": {f"{e} / {m}": n for (e, m), n in sorted(total.items())},
              "to_inspect": conflicts}
    args.out.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps({k: v for k, v in result.items() if k != "to_inspect"}, indent=2), f"to inspect: {len(conflicts)}")


if __name__ == "__main__":
    main()
