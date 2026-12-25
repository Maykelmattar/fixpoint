"""The parsing in scripts/p3/pointer_targets_probe.py, on lvalues and target sets Eva printed in the corpus."""

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("pointer_targets_probe", ROOT / "scripts/p3/pointer_targets_probe.py")
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)


def test_pointer():
    assert probe.pointer("*(p + i_1)") == "p"
    assert probe.pointer("*((long long *)a)") == "a"
    assert probe.pointer("(*(cost + minpoint))[i]") == "cost"
    assert probe.pointer("((P *)a_0)->y") == "a_0"
    assert probe.pointer("(d + i)->mark") == "d"
    assert probe.pointer("pQueue->array[pQueue->first]") == "pQueue"
    assert probe.pointer("s[i]") is None  # an array, not read through a pointer
    assert probe.pointer("minus[i].x") is None


def test_bases():
    assert probe.bases("{{ __malloc_main_l14 -> [0..68719476672],0%32 }} (size:<32>)") == ["__malloc_main_l14"]
    assert probe.bases("{{ fare -> [3264..326400],0%32; time -> [3264..326400],0%32 }} (size:<32>)") == ["fare", "time"]
    assert probe.bases("{{ s_str -> [0..8184],0%8;\n   \"1\" -> {0; 8} }} (size:<8>)") == ["s_str", '"1"']
    assert probe.bases("{{  }} (size:Top)") == []


def test_classify():
    idents = {"p", "a", "b", "score", "num1", "xx", "n"}
    assert probe.classify("__malloc_main_l14", "p", idents) == "heap"
    assert probe.classify("__malloc_w_main_l75", "p", idents) == "heap"
    assert probe.classify("score", "num1", idents) == "variable"
    assert probe.classify("n", "n", idents) == "same_name"
    assert probe.classify("b", "b_0", idents) == "same_name"  # CIL renamed the parameter b to b_0
    assert probe.classify("main_xx", "p", idents, {"main"}) == "variable"  # a static local of main
    assert probe.classify('"JOI"', "p", idents) == "other"
    assert probe.classify("__va_args", "p", idents) == "other"


def test_program(tmp_path):
    source = tmp_path / "s.c"
    source.write_text("int a[4];\nvoid f(int *q) {\n  *q = 1;\n}\nint main(void) {\n  int *p = malloc(8);\n"
                      "  *p = 2;\n  f(a);\n  return 0;\n}\n")
    def fact(**kw):
        return {"tool": "eva", "file": str(source), "path": str(source), **kw}
    rows = [fact(kind="function", function="f", line=2), fact(kind="function", function="main", line=5),
            fact(kind="address", function="f", line=3, lval="*q", targets="{{ a -> {0} }} (size:<32>)"),
            fact(kind="address", function="main", line=7, lval="*p", targets="{{ __malloc_main_l6 -> {0} }} (size:<32>)"),
            fact(kind="address", function="main", line=8, lval="a[0]", targets="{{ a -> {0} }} (size:<32>)")]
    facts = tmp_path / "facts.jsonl"
    facts.write_text("".join(json.dumps(r) + "\n" for r in rows))
    result = probe.program(facts)
    by_line = {f["line"]: f for f in result["facts"]}
    assert set(by_line) == {3, 7}  # a[0] is a direct array access
    assert by_line[3] == {"line": 3, "kinds": ["variable"], "n_targets": 1, "via_parameter": True, "heap_named": False,
                          "vla": False, "variable_assigned": False, "non_trivial": True}
    assert by_line[7]["kinds"] == ["heap"] and by_line[7]["heap_named"] and not by_line[7]["via_parameter"]
    assert not by_line[7]["vla"] and not by_line[7]["non_trivial"]


def test_assigned_and_vla(tmp_path):
    source = tmp_path / "s.c"
    source.write_text("int main(void) {\n  int n = 3, buf[4];\n  int *p = buf;\n  int a[n];\n  *p = 1;\n"
                      "  a[0] = 2;\n  return 0;\n}\n")
    rows = [{"tool": "eva", "file": str(source), "path": str(source), **kw} for kw in (
        {"kind": "function", "function": "main", "line": 1},
        {"kind": "address", "function": "main", "line": 5, "lval": "*p", "targets": "{{ buf -> {0} }} (size:<32>)"},
        {"kind": "address", "function": "main", "line": 6, "lval": "*(a + 0)",
         "targets": "{{ __malloc_main_l4 -> {0} }} (size:<32>)"})]
    facts = tmp_path / "facts.jsonl"
    facts.write_text("".join(json.dumps(r) + "\n" for r in rows))
    by_line = {f["line"]: f for f in probe.program(facts)["facts"]}
    assert by_line[5]["variable_assigned"] and not by_line[5]["non_trivial"]  # `int *p = buf;`
    assert by_line[6]["vla"] and by_line[6]["heap_named"] and not by_line[6]["non_trivial"]  # `int a[n];`
