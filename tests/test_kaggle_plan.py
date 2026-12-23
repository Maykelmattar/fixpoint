"""scripts/kaggle/plan.py: every run once, each GPU within the budget, seed 42 first."""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_plan_covers_the_matrix_within_the_budget():
    out = subprocess.run([sys.executable, str(ROOT / "scripts/kaggle/plan.py"), "--done", "36"],
                         capture_output=True, text=True, check=True).stdout.splitlines()
    sessions = [line.split("\t") for line in out if not line.startswith("#")]
    indices = [int(i) for _, hours, idx in sessions for i in idx.split()]
    assert sorted(indices) == [i for i in range(60) if i != 36]  # PrimeVul (60-62) is over a 10 h budget
    assert out[-1].endswith("over the budget: 60 61 62")
    assert all(float(hours.rstrip("h")) <= 10 for _, hours, _ in sessions)
    listing = subprocess.run([sys.executable, str(ROOT / "scripts/cluster/m1_encoders.py"), "--list"],
                             capture_output=True, text=True, check=True).stdout
    seed = {int(r.split("\t")[0]): int(r.split("\t")[3]) for r in listing.splitlines()}
    first_other = next(k for k, i in enumerate(indices) if seed[i] != 42)
    assert all(seed[i] == 42 for i in indices[:first_other]) and all(seed[i] != 42 for i in indices[first_other:])
