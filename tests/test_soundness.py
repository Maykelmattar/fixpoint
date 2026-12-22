"""Soundness check of Eva facts against traced runs (src/fixpoint/soundness.py)."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from fixpoint import soundness
from fixpoint.values import parse_value

ROOT = Path(__file__).resolve().parents[1]
SUM = ROOT / "tests/fixtures/soundness/sum.c"
needs_tools = pytest.mark.skipif(not (shutil.which("gdb") and shutil.which("gcc")), reason="needs gdb and gcc")


def stmt(sid, line, text, kind="assign", reachable=True):
    return {"tool": "eva", "kind": "statement", "function": "main", "file": str(SUM), "line": line, "sid": sid,
            "text": text, "stmt_kind": kind, "reachable": reachable}


def val(sid, line, lval, value, c_type="int", when="before"):
    return {"tool": "eva", "kind": "value", "function": "main", "file": str(SUM), "line": line, "sid": sid,
            "lval": lval, "type": c_type, "when": when, "value": value, "parsed": parse_value(value),
            "singleton": value.startswith("{") and ";" not in value, "id": f"sum:{sid}:{lval}"}


def facts(n_at_12="[-2147483648..100]", reachable_12=True, s_at_7="{0; 1; 3}"):
    """Correct facts for sum.c (what Eva reports), with knobs to make them wrong."""
    return [
        {"tool": "eva", "kind": "function", "function": "main", "file": str(SUM), "line": 2, "called": True},
        stmt(30, 3, "int i = 9;", "local_init"), val(30, 3, "i", "{9}", when="after"),
        stmt(40, 4, 'scanf("%d",& n);', "call"), val(40, 4, "n", "UNINITIALIZED"),
        stmt(50, 5, "int s = 0;", "local_init"), val(50, 5, "s", "{0}", when="after"),
        # for (i = 0; i < 3; i++): entered with i = 9, re-entered at i++ with i in {0, 1, 2}
        stmt(60, 6, "i = 0;"), val(60, 6, "i", "{9}"),
        stmt(61, 6, "", "loop"),
        stmt(62, 6, "if (i < 3)", "if"), val(62, 6, "i", "{0; 1; 2; 3}"),
        stmt(63, 6, "i ++;"), val(63, 6, "i", "{0; 1; 2}"),
        stmt(70, 7, "s += i;"), val(70, 7, "s", s_at_7), val(70, 7, "i", "{0; 1; 2}"),
        stmt(90, 9, "if (n > 100)", "if"), val(90, 9, "n", "[-2147483648..2147483647]"),
        stmt(100, 10, 'printf("big\\n");', "call"),
        stmt(120, 12, "s += n;", reachable=reachable_12), val(120, 12, "s", "{3}"), val(120, 12, "n", n_at_12),
        stmt(130, 13, 'printf("%d\\n",s);', "call"), val(130, 13, "s", "[-2147483645..103]"),
    ]


def run(tmp_path, rows, stdin="5\n", expected="8\n"):
    path = tmp_path / "facts.jsonl"
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))
    return soundness.check_program(SUM, path, stdin, expected)


@needs_tools
def test_correct_facts_pass_and_loop_header_is_sound(tmp_path):
    result = run(tmp_path, facts())
    assert result.status == "traced_ok" and result.violations == []
    # i at line 6 (4 steps, union of the header's facts), s and i at line 7 (3 steps each), n at 9, s and n at 12,
    # s at 13
    assert result.compared == result.passed == 4 + 6 + 1 + 2 + 1
    # s and n are read by no statement of line 6 (4 steps); line 4's fact says n is uninitialized (i has no fact
    # there); line 5 has only "after" facts
    assert result.not_comparable["multi_statement_line"] == 8
    assert result.not_comparable["eva_uninitialized"] == 1
    assert result.not_comparable["no_fact"] >= 2


@needs_tools
def test_partial_header_facts_are_not_compared(tmp_path):
    # Drop the facts of i = 0 and i++ but keep the statements: the condition's fact alone ({0;1;2;3}) does not
    # hold at the header's first entry (i = 9), so the header must not be compared.
    rows = [r for r in facts() if not (r["kind"] == "value" and r.get("sid") in (60, 63))]
    result = run(tmp_path, rows)
    assert result.violations == []
    assert result.compared == result.passed == 14 - 4
    assert result.not_comparable["multi_statement_line"] == 8 + 4
    assert soundness.contains(parse_value("{0; 1; 2; 3}"), "int", "int", 9) is False


@needs_tools
def test_out_of_range_value_is_a_violation(tmp_path):
    result = run(tmp_path, facts(n_at_12="[10..20]"))
    assert [(v["type"], v["line"], v["lval"], v["observed"]) for v in result.violations] == [
        ("value_out_of_range", 12, "n", 5)]


@needs_tools
def test_dead_line_that_executes_is_a_violation(tmp_path):
    result = run(tmp_path, facts(reachable_12=False))
    assert [(v["type"], v["line"]) for v in result.violations] == [("dead_line_executed", 12)]
    rows = [r if r.get("sid") != 100 else {**r, "reachable": False} for r in facts()]
    assert run(tmp_path, rows).violations == []  # line 10 is dead and does not run for n = 5


@needs_tools
def test_precision(tmp_path):
    result = run(tmp_path, facts())
    entries = {(e["kind"], e.get("ratio"), e["singleton"]) for e in result.precision}
    assert ("int", 2.0, False) in entries  # s at line 7: Eva {0;1;3} (width 4) vs observed {0,1} (width 2)
    assert ("int", 1.0, True) in entries  # s at line 12: Eva {3}, observed 3
    assert ("int", 2**32 / 1, False) in entries  # n at line 9: full int range vs one observed value
    assert all(e["kind"] == "int" for e in result.precision)
    summary = soundness.summarize({"p/s": soundness.as_dict(result)})
    assert summary["precision"]["int"]["facts"] == len(result.precision)
    assert summary["values_compared"] == result.compared and summary["violations"] == []


@needs_tools
def test_output_mismatch_is_skipped(tmp_path):
    result = run(tmp_path, facts(n_at_12="[10..20]"), expected="9\n")
    assert result.status == "output_mismatch" and result.compared == 0 and result.violations == []


def test_complete_lines():
    text = 'int f(int a,\n  int b) {\n  x =\n    g(&x);\n  y = 1; /* ; ( */\n  if (a &&\n      b) {\n  s = ")";\n}\n'
    assert soundness.complete_lines(text) == {5, 9}  # line 8 follows an unbalanced line: excluded


def test_value_shapes():
    assert soundness.contains(parse_value("[0..120],0%8"), "int", "int", 16) is True
    assert soundness.contains(parse_value("[0..120],0%8"), "int", "int", 17) is False
    assert soundness.contains(parse_value("{{ NULL ; &x }}"), "pointer", "int *", 0) is True
    assert soundness.contains(parse_value("{{ &x }}"), "pointer", "int *", 0) is False
    assert soundness.contains(parse_value("[-1. .. 2.5]"), "float", "double", 2.5) is True
    assert soundness.contains(parse_value("[-1. .. 2.5]"), "float", "double", 2.6) is False
    assert soundness.observed_number("\xff", "int") == -1  # plain char is signed on x86_64
    assert soundness.category("unsigned long") == "int" and soundness.category("char [4]") == "array"


@needs_tools
def test_script_resumes_and_fails_on_violation(tmp_path):
    codenet = tmp_path / "codenet"
    io = codenet / "derived/input_output/data/p00001"
    io.mkdir(parents=True)
    (io / "input.txt").write_text("5\n")
    (io / "output.txt").write_text("8\n")
    facts_dir = tmp_path / "facts/p00001/s1"
    facts_dir.mkdir(parents=True)
    (facts_dir / "facts.jsonl").write_text("".join(json.dumps(r) + "\n" for r in facts(n_at_12="[10..20]")))
    manifest = tmp_path / "manifest.jsonl"
    manifest.write_text(json.dumps({"problem_id": "p00001", "submission_id": "s1", "path": str(SUM)}) + "\n"
                        + json.dumps({"problem_id": "p00002", "submission_id": "s2", "path": str(SUM)}) + "\n")
    cmd = [sys.executable, str(ROOT / "scripts/p2/soundness.py"), "--manifest", str(manifest), "--facts-root",
           str(tmp_path / "facts"), "--codenet", str(codenet), "--out", str(tmp_path / "out"), "--jobs", "1"]
    first = subprocess.run(cmd, capture_output=True, text=True)
    assert first.returncode != 0 and "1 violation" in first.stderr
    summary = json.loads((tmp_path / "out/soundness.json").read_text())
    assert summary["programs_executed"] == 1 and summary["skipped_rows"] == {"no_facts": 1, "no_input": 0, "no_output": 0}
    assert summary["violations"][0]["program"] == "p00001/s1"
    again = subprocess.run(cmd, capture_output=True, text=True)
    assert "0 to check" in again.stdout
    # re-extracted facts (now correct) are rechecked instead of reusing the stale result
    (facts_dir / "facts.jsonl").write_text("".join(json.dumps(r) + "\n" for r in facts()))
    third = subprocess.run(cmd, capture_output=True, text=True)
    assert third.returncode == 0 and "1 to check" in third.stdout


def alarm(line, status="unknown"):
    return {"tool": "eva", "kind": "property", "function": "main", "file": str(SUM), "line": line,
            "property_kind": "signed_overflow", "status": status, "property": "-2147483648 <= s + n"}


@needs_tools
def test_violation_after_an_alarm_is_possible_ub(tmp_path):
    # An unknown alarm on line 7 runs before line 12: a run with undefined behavior there could break any later
    # fact, so the out-of-range n at line 12 is reported apart and does not fail the check.
    result = run(tmp_path, [*facts(n_at_12="[10..20]"), alarm(7)])
    assert result.violations == []
    assert [(v["type"], v["line"], v["first_alarm_line"]) for v in result.possible_ub] == [
        ("value_out_of_range", 12, 7)]
    # An alarm on line 12 itself acts during that step, after the snapshot: still a real violation.
    result = run(tmp_path, [*facts(n_at_12="[10..20]"), alarm(12)])
    assert [(v["type"], v["line"]) for v in result.violations] == [("value_out_of_range", 12)]
    # Valid and dead properties are not alarms.
    result = run(tmp_path, [*facts(n_at_12="[10..20]"), alarm(7, "valid"), alarm(9, "dead")])
    assert len(result.violations) == 1 and result.possible_ub == []


def test_float_tolerance_matches_eva_printing():
    # Eva prints 12 significant digits: 7/3 computed in double is 2.333333333333333
    assert soundness.contains(parse_value("{2.33333333333}"), "float", "double", 7.0 / 3.0) is True
    assert soundness.contains(parse_value("{2.33333333333}"), "float", "double", 2.3333334) is False
    assert soundness.contains(parse_value("{0.}"), "float", "float", 5e-7) is False  # relative, not absolute


def test_pointer_absolute_addresses_not_compared():
    assert soundness.contains(parse_value("{{ NULL + {4} }}"), "pointer", "int *", 4) is None
    assert soundness.contains(parse_value("{{ garbled mix of &{x} }}"), "pointer", "int *", 0) is None
