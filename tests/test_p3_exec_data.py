"""scripts/p3/exec_data.py: TRACED's execution estimation (branch coverage and runtime values) from K2 traces."""

import importlib.util
import json
import shutil
from pathlib import Path

import pytest

from fixpoint.tracer import trace

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("exec_data", ROOT / "scripts/p3/exec_data.py")
exec_data = importlib.util.module_from_spec(spec)
spec.loader.exec_module(exec_data)
needs_gdb = pytest.mark.skipif(not shutil.which("gdb"), reason="GDB is not installed")

PROGRAM = """#include <stdio.h>
#define MAX \\
  10
int sq(int v) { return v * v; }
int main(void) {
  int n, a, max = 0, sum = 0, i; /* a comment */
  scanf("%d", &n);
  for (i = 0; i < n; i++) { scanf("%d", &a); if (a > max) max = a; else { sum -= 1; } sum += a; }
  switch (n) { case 1: sum = 1; break; case 3: sum = sq(sum); break; default: ; }
  if (n > MAX) { printf("big %d\\n", n); } else if (n == 3) printf("three\\n");
  printf("%d %d\\n", sum, max);
  return 0;
}
"""


def test_relayout_keeps_directives_and_words_and_splits_statements():
    text, toks = exec_data.relayout(PROGRAM)
    lines = text.splitlines()
    assert lines[:3] == ["#include <stdio.h>", "#define MAX \\", "  10"]
    assert "for ( i = 0 ; i < n ; i ++ )" in lines and "if ( a > max )" in lines and "max = a ;" in lines
    assert "case 1 :" in lines and "else" in lines and 'printf ( "big %d\\n" , n ) ;' in lines
    assert all(t[2] for t in toks[:6]) and not toks[-1][2]
    # Only whitespace changed: the words are the original program's, comments dropped.
    original = [m.group() for m in exec_data.TOKEN.finditer(PROGRAM) if not m.group().startswith(("//", "/*"))]
    assert [t[0] for t in toks] == [w for w in original if w != "\\"]


def masked(example):
    words, branches = example["src_seq"].split(), example["branch_seq"].split()
    return [(words[k + 1], branches[k]) for k, w in enumerate(words) if w == exec_data.MASK]


@needs_gdb
def test_example_labels_branches_and_values(tmp_path):
    source, _ = exec_data.relayout(PROGRAM)
    path = tmp_path / "p.c"
    path.write_text(source)
    result = trace(path, "3 5 2 7\n", 30, expected="three\n169 7\n")
    assert result.status == "traced_ok", result.error
    ex = exec_data.example(source, "3 5 2 7\n", result)
    assert ex["entry_variables"] == "3 5 2 7"
    # for body, then, else, case 1, case 3 (default has no code), the last if's then, its else (an `if`) and
    # that if's then.
    assert masked(ex) == [("scanf", "1"), ("max", "1"), ("sum", "1"), ("sum", "0"), ("sum", "1"),
                          ("printf", "0"), ("if", "1"), ("printf", "1")]
    words, values = ex["src_seq"].split(), ex["value_seq"].split()
    assert len(words) == len(values) == len(ex["branch_seq"].split())
    pairs = [(w, v) for w, v in zip(words, values) if v != "##"]
    # The for header after its last run: i = 3 and n = 3; `sum = sq(sum)` leaves 169; the function's own return line
    # is the last of its call and shows its own snapshot.
    assert ("i", "POSITIVE-REG") in pairs and pairs.count(("sum", "POSITIVE-REG")) >= 4
    assert ("v", "POSITIVE-REG") in pairs
    assert '"big%d\\n"' in words  # whitespace inside literals deleted, as in the Fixpoint corpus
    assert not any(w in ("MAX", "printf", "scanf", "sq") for w, _ in pairs)


@needs_gdb
def test_values_after_a_block_ends_skip_a_shadowed_name(tmp_path):
    program = "int main(void) {\nint x = 1;\n{\nint x = 2;\nx = x + 5;\n}\nreturn x - 1;\n}\n"
    source, _ = exec_data.relayout(program)
    path = tmp_path / "s.c"
    path.write_text(source)
    result = trace(path, "", 10)
    assert result.status == "traced_ok", result.error
    ex = exec_data.example(source, "", result)
    lines = source.splitlines()
    values = ex["value_seq"].split()
    # `x = x + 5 ;` is followed by `return x - 1 ;`, where x is main's: that snapshot is another variable.
    at = lines.index("x = x + 5 ;")
    _, toks = exec_data.relayout(program)
    on_line = [values[k] for k, t in enumerate(toks) if t[1] == at + 1]
    assert on_line == ["##"] * 6
    assert values[[k for k, t in enumerate(toks) if t[1] == lines.index("int x = 2 ;") + 1][1]] == "POSITIVE-REG"


def test_braceless_bodies_and_empty_bodies():
    _, toks = exec_data.relayout("int main(void) { int i, s = 0; for (i = 0; i < 3; i++) if (i) s++; while (s) {} }")
    found = []
    k = 0
    while k < len(toks):
        k = exec_data.statement(toks, k, found) + 1
    words = [t[0] for t in toks]
    spans = sorted((words[first], words[last]) for _, first, last in found if first <= last)
    assert ("if", ";") in spans and ("s", ";") in spans  # the for body (the if) and the then body (s++)
    assert len(found) == 3  # the while's empty {} gives an empty span


@needs_gdb
def test_problem_examples_keep_only_traced_ok_runs(tmp_path):
    codenet = tmp_path / "codenet"
    (codenet / "data/p1/C").mkdir(parents=True)
    (codenet / "metadata").mkdir()
    (codenet / "data/p1/C/s1.c").write_text('#include <stdio.h>\nint main(void){int a; scanf("%d",&a);'
                                             ' if (a > 0) printf("pos\\n"); else printf("neg\\n"); return 0;}\n')
    (codenet / "data/p1/C/s2.c").write_text("int main(void){ return 1; }\n")
    (codenet / "metadata/p1.csv").write_text("submission_id,problem_id,language,status\n"
                                             "s1,p1,C,Accepted\ns2,p1,C,Accepted\ns3,p1,C,Wrong Answer\n")
    io = {"sample_input": ["5\n", "-2\n"], "sample_output": ["pos\n", "neg\n"]}
    out = tmp_path / "p1.jsonl"
    counts = exec_data.problem_examples(codenet, "p1", io, 10, 30, 0, 30, out)
    rows = [json.loads(x) for x in out.read_text().splitlines()]
    assert counts["kept"] == 2 and counts["traced_ok"] == 2 and sum(counts.values()) == 6
    assert {(r["submission_id"], r["input"]) for r in rows} == {("s1", 0), ("s1", 1)}
    for r in rows:
        assert masked(r) == [("printf", "1" if r["input"] == 0 else "0"), ("printf", "0" if r["input"] == 0 else "1")]


def test_relayout_refuses_a_literal_continued_on_the_next_line():
    with pytest.raises(ValueError):
        exec_data.relayout('int main(void) { char *s = "ab\\\ncd"; return 0; }')


def test_relayout_refuses_sources_that_ask_for_optimization():
    for source in ('#pragma GCC optimize("O3")\nint main(void) { return 0; }\n',
                   '__attribute__((optimize("Ofast"))) int main(void) { return 0; }\n'):
        with pytest.raises(ValueError):
            exec_data.relayout(source)
    exec_data.relayout('#pragma GCC target("avx2")\nint main(void) { int optimize = 0; return optimize; }\n')


def test_statements_move_past_stray_closers():
    source = "#if 1\nint main(void) {\n#else\nint main() {\n#endif\nint x = 1; if (x) x = 2;\n}\n}\nint f(void) { return 0; )\n"
    _, toks = exec_data.relayout(source)
    found, k, steps = [], 0, 0
    while k < len(toks) and steps < 100:
        k, steps = exec_data.statement(toks, k, found) + 1, steps + 1
    assert k >= len(toks)
