#!/usr/bin/env python3
"""Pack the M1 matrix (scripts/cluster/m1_encoders.py) into Kaggle GPU T4 x2 sessions.

    scripts/kaggle/plan.py [--d2a-hours 0.4] [--budget 10] [--done 36 39 ...]

run.sh gives index i to GPU i % 2, so each session is balanced per GPU. Cost of a run, in D2A runs, is
training samples x epochs plus a third of the validation samples evaluated, from the TRACED release sizes;
the D2A time comes from the 2026-12-23 smoke session (two D2A runs in parallel, 24 minutes).
Seed 42 (TRACED's) first. Runs longer than the budget (PrimeVul, 10 epochs over 175k functions) are listed apart.
"""

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
COST = {"d2a": 1.0, "devign": 8.0, "reveal": 4.5, "reveal-full": 2.7, "poj104": 7.6, "primevul": 60.0}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--d2a-hours", type=float, default=0.4, help="one D2A run on one T4")
    parser.add_argument("--budget", type=float, default=10, help="hours per GPU per session (Kaggle stops at 12)")
    parser.add_argument("--done", type=int, nargs="*", default=[])
    args = parser.parse_args()
    listing = subprocess.run([sys.executable, str(ROOT / "scripts/cluster/m1_encoders.py"), "--list"],
                             capture_output=True, text=True, check=True).stdout
    runs = [(int(i), task, model, int(seed)) for i, task, model, seed in (r.split("\t") for r in listing.splitlines())]
    runs = [r for r in runs if r[0] not in set(args.done)]
    hours = {r[0]: COST[r[1]] * args.d2a_hours for r in runs}
    apart = [r[0] for r in runs if hours[r[0]] > args.budget]
    runs = sorted((r for r in runs if hours[r[0]] <= args.budget), key=lambda r: (r[3] != 42, r[3], -COST[r[1]]))
    sessions: list[list] = []  # [gpu0 hours, gpu1 hours, indices]
    for index, *_ in runs:
        gpu = index % 2
        session = next((s for s in sessions if s[gpu] + hours[index] <= args.budget), None)
        if session is None:
            session = [0.0, 0.0, []]
            sessions.append(session)
        session[gpu] += hours[index]
        session[2].append(index)
    for k, (a, b, indices) in enumerate(sessions):
        print(f"s{k}\t{max(a, b):.1f}h\t{' '.join(map(str, indices))}")
    print(f"# {len(sessions)} sessions, about {sum(max(a, b) for a, b, _ in sessions):.0f} hours; "
          f"over the budget: {' '.join(map(str, apart)) or 'none'}")


if __name__ == "__main__":
    main()
