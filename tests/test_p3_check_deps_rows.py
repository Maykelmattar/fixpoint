import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("check_deps_rows", ROOT / "scripts/p3/check_deps_rows.py")
check_deps_rows = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check_deps_rows)

ROWS = [{"problem_id": "p1", "submission_id": "s1", "src_seq": "int x ;"},
        {"problem_id": "p2", "submission_id": "s2", "src_seq": "x = 1 ;"}]
DEPS = {"line_seq": [1, 1, 1], "dep_lines": [1], "ctrl_pairs": [], "data_pairs": ["2:1"]}


def write(path: Path, rows) -> Path:
    path.write_text("".join(json.dumps(row) + "\n" for row in rows))
    return path


@pytest.mark.parametrize("change, bad", [
    (lambda rows: rows, None),
    (lambda rows: [rows[0], {**rows[1], "src_seq": "x = 2 ;"}], "differ"),
    (lambda rows: [rows[0], {k: v for k, v in rows[1].items() if k != "dep_lines"}], "missing_fields"),
    (lambda rows: rows[:1], "unmatched_rows"),
    (lambda rows: rows + rows[:1], "unmatched_rows"),
])
def test_check_counts_every_kind_of_difference(tmp_path, change, bad):
    e2 = write(tmp_path / "e2.json", ROWS)
    deps = write(tmp_path / "deps.json", change([{**row, **DEPS} for row in ROWS]))
    counts = check_deps_rows.check(e2, deps)
    for key in ("differ", "missing_fields", "unmatched_rows"):
        assert (counts[key] > 0) == (key == bad), (key, counts)
