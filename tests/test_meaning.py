"""fixpoint.meaning: which questions have a reason to be asked."""

from fixpoint import meaning

PROGRAM = """\
#include <stdio.h>
#define N 10
int total;
int a[N];
int twice(int x) {
  if (x < 0)
    return 0;
  return 2 * x;
}
int one(void) { return 1; }
int main(void) {
  int i, n, *p = &total;
  scanf("%d", &n);
  i = 0;
  for (i = 0; i < N; i++) {
    a[i] = twice(i);
  }
  while (n > 0 &&
         n < 100) {
    n--;
    *p += a[n % N];
  }
  if (n == 7) return 1;
  total = 0;
  return total;
}
"""
FORMATS = {"value_range": "range", "branch": "pair", "reachability": "yes_no", "runtime_error": "yes_no",
           "local_safety": "yes_no", "dependencies": "names", "loop_bound": "count", "pointer_targets": "names"}


def row(family: str, question: str, function: str = "main", answer=True, code: str = PROGRAM, line: int = 0) -> dict:
    numbered = "\n".join(f"{n:4d} | {text}" for n, text in enumerate(code.splitlines(), 1))
    prompt = (f"Here is a C program (line numbers on the left of `|`). Executions start at `main`.\n\n"
              f"```c\n{numbered}\n```\n\nConsider every possible execution of the program. {question}\n\n"
              f"Give your final answer inside <answer></answer> tags, as x.")
    return {"family": family, "prompt": prompt, "format": FORMATS[family], "answer": answer, "target": "t",
            "file": "t.c", "function": function, "line": line}


def why(*args, **kwargs):
    return meaning.reason(row(*args, **kwargs))


def test_reachability_needs_a_guard_an_exit_or_a_call():
    assert why("reachability", "Can line 13 ever execute?")[1] == "always_runs"  # straight-line start of main
    assert why("reachability", "Can line 16 ever execute?")[0].startswith("inside the `for` block")
    assert why("reachability", "Can line 7 ever execute?", "twice")[0].startswith("the body of a control statement")
    assert why("reachability", "Can line 8 ever execute?", "twice")[0].startswith("after a possible exit at line 7")
    assert why("reachability", "Can line 24 ever execute?")[0].startswith("after a possible exit at line 23")
    assert why("reachability", "Can line 19 ever execute?")[1] == "mid_statement"  # second line of a condition
    called = why("reachability", "Can line 10 ever execute?", "one")
    assert "ever called" in called[0]


def test_value_range_rules():
    assert why("value_range", "Just before line 15 executes, which values can `i` hold?")[1] == "counter_at_its_for"
    assert why("value_range", "Just before line 20 executes, which values can `n` hold?")[0]
    assert why("value_range", "Just before line 24 executes, which values can `n` hold?")[0]
    assert why("value_range", "Just before line 16 executes, which values can `N` hold?")[1] == "named_constant"
    assert why("value_range", "Just before line 25 executes, which values can `total` hold?")[1] == \
        "set_by_constant_just_before"


def test_branch_dependencies_loops_pointers():
    assert why("branch", "At line 15, can the condition `i < 10` be true? Can it be false?")[1] == \
        "constant_loop_condition"
    assert "`n`" in why("branch", "At line 23, can the condition `n == 7` be true? Can it be false?")[0]
    deps = "Which parameters and global variables can the value returned by `{}` depend on?"
    assert why("dependencies", deps.format("one"), "one")[1] == "constant_result"
    assert "1 parameter" in why("dependencies", deps.format("twice"), "twice")[0]  # returns 0 or 2x: not constant
    assert "globals `a`, `total`" in why("dependencies", deps.format("main"), "main")[0]
    loop = "Each time the loop at line {} is entered, at most how many iterations can it run?"
    assert why("loop_bound", loop.format(15), answer=10)[1] == "constant_loop"
    assert why("loop_bound", loop.format(18), answer=2**31 - 1)[1] == "no_bound"
    assert why("loop_bound", loop.format(18), answer=99)[0]
    access = "At line {}, which variables can the access `{}` read or write?"
    assert why("pointer_targets", access.format(16, "a[i]"))[1] == "names_its_array"
    assert why("pointer_targets", access.format(21, "*p"))[0].startswith("`*p` goes through the pointer `p`")


def test_checks_and_well_posedness():
    check = "At line {}, the {} check `{}` guards against undefined behavior. Can it fail on some execution?"
    assert why("runtime_error", check.format(21, "memory access", r"\valid(&total)"))[1] == "plain_variable_access"
    assert why("runtime_error", check.format(21, "memory access", r"\valid(p)"))[0]
    assert why("reachability", "Can line 16 ever execute?", "kh_get_32")[1] == "function_not_shown"
    macro = "#include \"khash.h\"\nKHASH_MAP_INIT_INT(32, char)\nint main() {\n  if (x)\n    y();\n  return 0;\n}\n"
    assert why("reachability", "Can line 5 ever execute?", code=macro)[0]  # `main` found after the macro call


def test_select_drops_repeats_conflicts_and_same_fact():
    q16, q19 = "Can line 16 ever execute?", "Can line 19 ever execute?"
    rows = [row("reachability", q16), row("reachability", q16),  # repeated
            row("reachability", "Can line 20 ever execute?"), row("reachability", "Can line 21 ever execute?"),
            row("runtime_error", "At line 21, the memory access check `\\valid(p)` guards against undefined behavior."
                " Can it fail on some execution?", answer=True),
            row("runtime_error", "At line 21, the memory access check `\\valid(p)` guards against undefined behavior."
                " Can it fail on some execution?", answer=False),
            row("reachability", q19)]
    kept, report = meaning.select(rows)
    assert [r["prompt"].rsplit("program. ", 1)[1][:25] for r in kept] == ["Can line 16 ever execute?",
                                                                            "Can line 20 ever execute?"]
    assert report == {"reachability": {"repeated_question": 1, "same_fact_as_another": 1, "mid_statement": 1},
                      "runtime_error": {"conflicting_answers": 2}}
    assert all(r["reason"] for r in kept)


def test_blank_keeps_every_line():
    text = 'char c = \'\n/* x */ "a\\\nb" // c\nputs("{");\n'
    out = meaning.blank(text)
    assert out.count("\n") == text.count("\n") and "{" not in out and "x" not in out
    for unterminated in ("char c = '\nint x;\n", 'puts("abc\nint x;\n'):
        assert meaning.blank(unterminated).count("\n") == 2
