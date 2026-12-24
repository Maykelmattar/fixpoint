"""K2 traces are snapshots on entry to each source line."""

import json
import shutil
import signal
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


def test_array_limits_and_unknown_elements(tmp_path: Path) -> None:
    source = tmp_path / "arrays.c"
    source.write_text("""int main(void) {
    int exact[2][32] = {{1}, {2}};
    int wide[65] = {[64] = 9999};
    int rows[2][65] = {{0}};
    int square[9][9] = {{0}};
    struct item { int x; } items[1][1] = {{{3}}};
    return 0;
}
""")
    result = trace(source, "", 10)
    assert result.status == "traced_ok", result.error
    step = result.lines.index(7)
    assert result.categories[step] == {
        "exact": "KNOWN",
        "wide": "UNKNOWN",
        "rows": "UNKNOWN",
        "square": "UNKNOWN",
        "items": "UNKNOWN",
    }
    assert result.values[step]["exact"] == [[1] + [0] * 31, [2] + [0] * 31]
    for name in ("wide", "rows", "square"):
        preview = result.values[step][name]
        assert isinstance(preview, str) and "..." in preview
        assert preview.count("0") <= 64
    assert "9999" not in result.values[step]["wide"]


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
    assert summary["counts"] == dict(
        traced_ok=1, compile_fail=0, truncated=0, timeout=0, runtime_error=0, output_mismatch=0
    )
    assert summary["runs"][0]["submission_id"] == "s000000003"


def test_failures(tmp_path: Path) -> None:
    source = tmp_path / "failure.c"
    source.write_text("invalid C")
    assert trace(source, "", 10).status == "compile_fail"
    source.write_text("int main(void) {\n    return 17;\n}\n")
    result = trace(source, "", 10, expected="")
    assert result.exit_code == 17 and result.status == "runtime_error"
    assert trace(source, "", 0).status == "timeout"
    result = trace(FIXTURES / "loop.c", "", 10, expected="", max_steps=3)
    assert result.status == "truncated" and result.error == "step limit"
    assert result.lines == [2, 3, 4] and len(result.values) == 3
    assert result.exit_code is None and result.matched is None and result.branch_coverage == {}


def test_signal_exit(tmp_path: Path) -> None:
    source = tmp_path / "crash.c"
    source.write_text("#include <signal.h>\nint main(void) {\n    raise(SIGSEGV);\n    return 0;\n}\n")
    result = trace(source, "", 10)
    assert result.status == "runtime_error"
    assert result.exit_code == -signal.SIGSEGV
    assert result.error == "SIGSEGV"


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


def test_outer_local_before_shadowing_declaration(tmp_path: Path) -> None:
    source = tmp_path / "shadow.c"
    source.write_text("""int main(void) {
    int x = 1;
    {
        int y = x;
        int x = 2;
        return x + y - 3;
    }
}
""")
    result = trace(source, "", 10)
    assert result.status == "traced_ok", result.error
    assert result.values[result.lines.index(4)] == {"x": 1}
    assert result.values[result.lines.index(5)] == {"x": 1, "y": 1}
    assert result.values[result.lines.index(6)] == {"x": 2, "y": 1}


def test_codenet_style_missing_includes_compile() -> None:
    """CodeNet C submissions often omit #include; TRACED's older GCC accepted them."""
    result = trace(FIXTURES / "no_includes.c", "5\n", 10.0, expected="pos\n")
    assert result.status == "traced_ok", result.error
    assert result.lines == [3, 4, 5, 8, 9]  # "int x;" has no code
    assert result.matched is True


def test_statements_on_the_opening_brace_line(tmp_path: Path) -> None:
    source = tmp_path / "brace.c"
    source.write_text(
        "int max(int a, int b) { if (a > b) return a;\n    return b;\n}\n"
        "int main(void) { int n = max(5, 3);\n    return n - 5;\n}\n"
    )
    result = trace(source, "", 10)
    assert result.status == "traced_ok", result.error
    assert result.lines == [4, 1, 3, 5, 6]
    assert result.functions == ["main", "max", "max", "main", "main"]
    assert result.values[1] == {"a": 5, "b": 3}  # arguments are stored before the first stop


def test_recursion_on_one_line_keeps_each_frame(tmp_path: Path) -> None:
    source = tmp_path / "rec.c"
    source.write_text(
        "int fact(int n) {\n    if (n <= 1) return 1;\n    return n * fact(n - 1);\n}\n"
        "int main(void) {\n    return fact(3) - 6;\n}\n"
    )
    result = trace(source, "", 10)
    assert result.status == "traced_ok", result.error
    assert result.lines == [6, 2, 3, 2, 3, 2, 4, 4, 4, 7]
    assert [step.get("n") for step in result.values[6:9]] == [1, 2, 3]


def test_loop_on_one_line_records_each_iteration(tmp_path: Path) -> None:
    source = tmp_path / "oneline.c"
    source.write_text(
        "int main(void) {\n    int n = 0;\n    for (int i = 0; i < 3; i++) n += i;\n    return n - 3;\n}\n"
    )
    result = trace(source, "", 10)
    assert result.status == "traced_ok", result.error
    assert result.lines == [2, 3, 3, 3, 3, 4, 5]  # entry, then one step per iteration
    assert result.values[1:5] == [{"n": 0}, {"i": 0, "n": 0}, {"i": 1, "n": 0}, {"i": 2, "n": 1}]


def test_for_header_counter_is_shown_once_initialized(tmp_path: Path) -> None:
    source = tmp_path / "header.c"
    source.write_text(
        "int main(void) {\n    int n = 0;\n    for (int i = 0; i < 2; i++)\n        n += i;\n    return n - 1;\n}\n"
    )
    result = trace(source, "", 10)
    assert result.status == "traced_ok", result.error
    assert result.lines == [2, 3, 4, 3, 4, 3, 5, 6]
    assert result.values[1] == {"n": 0}  # first run of the header: i not initialized yet
    assert result.values[3] == {"i": 0, "n": 0}  # later runs show the counter before i++


def test_second_call_hides_declarations_until_they_run(tmp_path: Path) -> None:
    source = tmp_path / "twice.c"
    source.write_text(
        "int sum(int n) {\n    int s = 0;\n    for (int i = 0; i < n; i++) s += i;\n    return s;\n}\n"
        "int main(void) {\n    return sum(2) + sum(2) - 2;\n}\n"
    )
    result = trace(source, "", 10)
    assert result.status == "traced_ok", result.error
    calls = [i for i, line in enumerate(result.lines) if line == 2]
    assert len(calls) == 2
    for start in calls:  # both calls: s and i are hidden until their lines have run in this call
        assert result.values[start] == {"n": 2}
        assert result.values[start + 1] == {"n": 2, "s": 0}


def test_calls_number_each_call_and_declared_lines(tmp_path: Path) -> None:
    source = tmp_path / "calls.c"
    source.write_text(
        "int fact(int n) {\n    if (n <= 1) return 1;\n    return n * fact(n - 1);\n}\n"
        "int main(void) {\n    int x = fact(2);\n    {\n        int x = 5;\n        x++;\n    }\n    return x - 2;\n}\n"
    )
    result = trace(source, "", 10)
    assert result.status == "traced_ok", result.error
    # main is call 0; fact(2) is call 1 and fact(1) call 2, recursion at a new frame pointer.
    steps = list(zip(result.lines, result.calls))
    assert steps[:5] == [(6, 0), (2, 1), (3, 1), (2, 2), (4, 2)]
    assert {c for line, c in steps if line == 3} == {1}
    inner = result.lines.index(9)
    assert result.declared[inner]["x"] == 8  # the inner x, shadowing main's
    assert result.declared[result.lines.index(11)]["x"] == 6
    assert result.line_coverage[2] == 2 and result.line_coverage[9] == 1 and 7 not in result.line_coverage
