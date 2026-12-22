"""Analysable qsort/bsearch models for Eva (frama_c/libc/fixpoint_qsort.c, fixpoint_bsearch.c)."""

import importlib.util
import json
import os
import shutil
import sys
from pathlib import Path

import pytest
import yaml

from fixpoint.spec import FIXPOINT_LIBC, Target

ROOT = Path(__file__).resolve().parents[1]
STUBS = {"qsort": "$(FIXPOINT_LIBC)/fixpoint_qsort.c", "bsearch": "$(FIXPOINT_LIBC)/fixpoint_bsearch.c"}
PROGRAM = """#include <stdio.h>
#include <stdlib.h>
int cmp(const void *a, const void *b) {
  int x = *(const int *)a;
  int y = *(const int *)b;
  return x - y;
}
int main(void) {
  int n, a[100];
  scanf("%d", &n);
  if (n < 1 || n > 100) return 0;
  for (int i = 0; i < n; i++) scanf("%d", &a[i]);
  qsort(a, n, sizeof(int), cmp);
  int key = 5;
  int *hit = bsearch(&key, a, n, sizeof(int), cmp);
  printf("%d %d\\n", a[0], hit != NULL);
  return 0;
}
"""
# Struct with padding: a model that swaps through char reads uninitialized padding, which Eva treats as undefined
# behaviour, so it cut every swap and claimed p[0].k stayed 0 (the run prints -4).
PADDED = """#include <stdio.h>
#include <stdlib.h>
typedef struct { int k; double v; } P;
int cmp(const void *a, const void *b) { return ((const P *)a)->k - ((const P *)b)->k; }
int main(void) {
  int n; P p[50];
  scanf("%d", &n);
  if (n < 1 || n > 50) return 0;
  for (int i = 0; i < n; i++) { p[i].k = -i; p[i].v = i * 0.5; }
  qsort(p, n, sizeof(P), cmp);
  int first = p[0].k;
  printf("%d\\n", first);
  return 0;
}
"""


def corpus():
    spec = importlib.util.spec_from_file_location("codenet_corpus", ROOT / "scripts/p2/codenet_corpus.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules["codenet_corpus"] = module
    spec.loader.exec_module(module)
    return module


def test_which_programs_get_stubs():
    lib = corpus().callback_library
    head = "#include <stdio.h>\n#include <stdlib.h>\n"
    assert lib(PROGRAM, STUBS) == [STUBS["qsort"], STUBS["bsearch"]]
    assert lib(head + "int main(void) { /* qsort(a, n, 4, cmp); */ return 0; }", STUBS) == []
    assert lib(head + 'int main(void) { puts("qsort(x)"); return 0; }', STUBS) == []
    own = head + "void qsort(int *a, int n) { }\nint main(void) { int a[2]; qsort(a, 2); return 0; }"
    assert lib(own, STUBS) == []  # the program's own qsort is analysed instead
    own_bsearch = head + "static int *bsearch(int *a, int n, int k)\n{ return a; }\nint main(void) {\n" \
        "  int a[2]; qsort(a, 2, 4, 0); return *bsearch(a, 2, 1); }"
    assert lib(own_bsearch, STUBS) == [STUBS["qsort"]]  # each function on its own
    if_call = head + "int main(void) { int k = 1, a[2];\n  if (bsearch(&k, a, 2, 4, 0) == NULL) {\n    return 1; }\n}"
    assert lib(if_call, STUBS) == [STUBS["bsearch"]]
    macro = head + "#define SORT(a, n) qsort(a, n, sizeof *(a), cmp)\nint run(int *a)\n{ SORT(a, 2); return 0; }"
    assert lib(macro, STUBS) == [STUBS["qsort"]]
    assert lib(head + "#define $ qsort\nint main(void) { int a[2]; $(a, 2, 4, 0); }", STUBS) == [STUBS["qsort"]]
    # Without <stdlib.h> qsort is implicitly `int qsort()`, which conflicts with the model: dropped.
    assert lib("#include <stdio.h>\nint main(void) { int a[2]; qsort(a, 2, 4, 0); }", STUBS) is None
    assert lib("#include <stdio.h>\nint main(void) { return 0; }", STUBS) == []
    assert lib('#include "stdlib.h"\nint main(void) { int a[2]; qsort(a, 2, 4, 0); }', STUBS) == [STUBS["qsort"]]
    assert lib("//#include <stdlib.h>\nint main(void) { int a[2]; qsort(a, 2, 4, 0); }", STUBS) is None


def test_spec_library_is_analysed_but_not_a_source(tmp_path):
    (tmp_path / "p.c").write_text(PROGRAM)
    spec = tmp_path / "p.yaml"
    spec.write_text(yaml.safe_dump({"name": "p", "sources": ["p.c"], "library": list(STUBS.values())}))
    target = Target.load(spec)
    assert target.sources == [tmp_path / "p.c"]
    assert target.library_sources == [FIXPOINT_LIBC / "fixpoint_qsort.c", FIXPOINT_LIBC / "fixpoint_bsearch.c"]
    assert all(path.is_file() and str(path) in target.frama_c_args() for path in target.library_sources)


FRAMAC = os.environ.get("FRAMAC") or shutil.which("frama-c")


def extract(tmp_path, name, source, library):
    from fixpoint.cli import extract_one

    (tmp_path / f"{name}.c").write_text(source)
    spec = tmp_path / f"{name}.yaml"
    spec.write_text(yaml.safe_dump({"name": name, "sources": [f"{name}.c"], "machdep": "x86_64", "library": library}))
    extract_one(spec, tmp_path / "out", ["eva"], 1, 300)
    facts = tmp_path / "out" / name / "facts.jsonl"
    return facts, [json.loads(line) for line in facts.read_text().splitlines()]


@pytest.mark.skipif(FRAMAC is None or not shutil.which("gdb"), reason="needs Frama-C, gdb and gcc")
def test_comparator_is_analysed_and_sound(tmp_path):
    from fixpoint import soundness

    runs = {name: extract(tmp_path, name, PROGRAM, library) for name, library in
            (("plain", []), ("stubs", list(STUBS.values())))}
    called = {name: {f["function"]: f["called"] for f in facts if f["kind"] == "function" and f["tool"] == "eva"}
              for name, (_, facts) in runs.items()}
    assert called["plain"]["cmp"] is False and called["stubs"]["cmp"] is True
    stubs = runs["stubs"][1]
    assert any(f["kind"] == "value" and f["function"] == "cmp" for f in stubs)
    assert all(Path(f["file"]).name == "stubs.c" for f in stubs)  # nothing mined from the models
    for name, violations in (("plain", True), ("stubs", False)):
        result = soundness.check_program(tmp_path / f"{name}.c", runs[name][0], "4\n9 5 7 1\n", "1 1\n")
        assert result.status == "traced_ok"
        assert bool(result.violations) is violations, result.violations


@pytest.mark.skipif(FRAMAC is None or not shutil.which("gdb"), reason="needs Frama-C, gdb and gcc")
def test_padded_structs_are_sorted_soundly(tmp_path):
    from fixpoint import soundness

    facts_path, facts = extract(tmp_path, "padded", PADDED, [STUBS["qsort"]])
    first = [f for f in facts if f["kind"] == "value" and f["lval"] == "first" and f["when"] == "after"]
    assert first and all(soundness.contains(f["parsed"], "int", "int", -4) for f in first), first
    result = soundness.check_program(tmp_path / "padded.c", facts_path, "5\n", "-4\n")
    assert result.status == "traced_ok" and not result.violations, result.violations
