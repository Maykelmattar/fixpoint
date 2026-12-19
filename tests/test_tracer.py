"""K2 traces are snapshots on entry to each source line."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from fixpoint.tracer import trace

FIXTURES = Path(__file__).parent / "fixtures" / "tracer"
STDIN = FIXTURES / "codenet/data/p02388/C/s000000003.c"
pytestmark = pytest.mark.skipif(not shutil.which("gdb"), reason="GDB is not installed")


def test_loop() -> None:
    result = trace(FIXTURES / "loop.c", "", 10)
    assert result.status == "traced_ok"
    assert result.exit_code == 0
    assert result.lines == [2, 3, 4, 3, 4, 3, 6, 7]
    assert result.values == [{}, {"i": 0}, {"i": 0}, {"i": 1}, {"i": 1}, {"i": 2}, {"i": 2}, {"i": 2}]
    assert result.categories == [{}, {"i": "ZERO"}, {"i": "ZERO"}] + [{"i": "POSITIVE-REG"}] * 5
    assert result.branch_coverage == {3: [2, 1]}


def test_branch() -> None:
    result = trace(FIXTURES / "branch.c", "", 10)
    assert result.status == "traced_ok"
    assert result.lines == [2, 3, 4, 7, 8]
    assert result.values == [{}, {"x": -1}, {"x": -1}, {"x": 7}, {"x": 7}]
    assert result.categories == [
        {},
        {"x": "NEGATIVE-REG"},
        {"x": "NEGATIVE-REG"},
        {"x": "POSITIVE-REG"},
        {"x": "POSITIVE-REG"},
    ]
    assert result.branch_coverage == {3: [1, 0]}


def test_call() -> None:
    result = trace(FIXTURES / "call.c", "", 10)
    assert result.status == "traced_ok"
    assert result.values[result.lines.index(2)] == {"n": 3}
    assert result.values[result.lines.index(7)] == {"x": 6}
    assert set(result.functions) == {"main", "twice"}


def test_array() -> None:
    result = trace(FIXTURES / "array.c", "", 10)
    assert result.status == "traced_ok"
    assert result.values[1:3] == [{"a": [1, 2, 3]}, {"a": [1, -4, 3]}]
    assert result.categories[2] == {"a": "KNOWN"}


def test_stdin_and_cli() -> None:
    result = trace(STDIN, "4", 10, expected="wrong")
    assert result.status == "output_mismatch"
    assert result.stdout == "64\n"
    assert result.matched is False
    assert result.values[result.lines.index(6)] == {"n": 4}
    output = subprocess.check_output(
        [sys.executable, "-m", "fixpoint.tracer", STDIN, "--expected", "64"], text=True, input="4\n"
    )
    data = json.loads(output)
    assert data["matched"] is True
    assert data["stdout"] == "64\n"
    assert data["status"] == "traced_ok"


def test_validate(tmp_path: Path) -> None:
    script = FIXTURES.parents[2] / "scripts/trace/validate.py"
    args = [
        sys.executable,
        script,
        "--codenet",
        FIXTURES / "codenet",
        "--inputs",
        FIXTURES / "inputs.json",
        "-n",
        "100",
        "--seed",
        "0",
    ]
    summary = json.loads(subprocess.check_output(args, cwd=tmp_path))
    assert summary == json.loads((tmp_path / "runs/k2/summary.json").read_text())
    assert summary["counts"] == dict(traced_ok=1, compile_fail=0, timeout=0, runtime_error=0, output_mismatch=0)
    assert summary["runs"][0]["submission_id"] == "s000000003"


def test_failures(tmp_path: Path) -> None:
    source = tmp_path / "failure.c"
    source.write_text("invalid C")
    assert trace(source, "", 10).status == "compile_fail"
    source.write_text("int main(void) {\n    return 17;\n}\n")
    result = trace(source, "", 10, expected="")
    assert result.exit_code == 17 and result.status == "runtime_error"
    assert trace(source, "", 0).status == "timeout"
    result = trace(FIXTURES / "loop.c", "", 10, max_steps=3)
    assert result.status == "timeout"
    assert result.lines == [2, 3, 4]


def test_categories() -> None:
    result = trace(FIXTURES / "types.c", "", 10)
    assert result.status == "traced_ok"
    assert result.categories[-1] == {
        "small": "NEGATIVE-VS",
        "big": "POSITIVE-VL",
        "x": "POSITIVE-REG",
        "c": "ALPHA",
        "d": "NOT_ALPHA",
        "e": "NULL",
        "p": "NOT_NULL",
        "q": "NULL",
        "ok": "TRUE",
    }


def test_shadowed_local(tmp_path: Path) -> None:
    source = tmp_path / "shadow.c"
    source.write_text(
        "int main(void) {\n    int x = 1;\n    {\n        int x = 2;\n        x++;\n    }\n    return x - 1;\n}\n"
    )
    result = trace(source, "", 10)
    assert result.status == "traced_ok"
    assert result.values[result.lines.index(5)] == {"x": 2}
    assert result.values[result.lines.index(7)] == {"x": 1}


def test_codenet_style_missing_includes_compile() -> None:
    """CodeNet C submissions often omit #include; TRACED's older GCC accepted them."""
    if shutil.which("gdb") is None:
        pytest.skip("gdb is not installed")
    result = trace(FIXTURES / "no_includes.c", "5\n", 10.0, expected="pos\n")
    assert result.status == "traced_ok", result.error
    assert result.lines == [3, 4, 5, 8, 9]  # "int x;" has no code
    assert result.matched is True
