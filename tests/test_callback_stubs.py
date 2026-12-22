"""Analysable qsort/bsearch models for Eva (frama_c/libc/fixpoint_callbacks.c)."""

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
STUBS = "$(FIXPOINT_LIBC)/fixpoint_callbacks.c"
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


def corpus():
    spec = importlib.util.spec_from_file_location("codenet_corpus", ROOT / "scripts/p2/codenet_corpus.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules["codenet_corpus"] = module
    spec.loader.exec_module(module)
    return module


def test_which_programs_get_stubs():
    needs = corpus().needs_callback_stubs
    assert needs(PROGRAM)
    assert not needs("int main(void) { /* qsort(a, n, 4, cmp); */ return 0; }")
    assert not needs('int main(void) { puts("qsort(x)"); return 0; }')  # inside a string literal
    own = "void qsort(int *a, int n) { }\nint main(void) { int a[2]; qsort(a, 2); return 0; }"
    assert not needs(own)  # the program's own qsort is analysed instead


def test_spec_library_is_analysed_but_not_a_source(tmp_path):
    (tmp_path / "p.c").write_text(PROGRAM)
    spec = tmp_path / "p.yaml"
    spec.write_text(yaml.safe_dump({"name": "p", "sources": ["p.c"], "library": [STUBS]}))
    target = Target.load(spec)
    assert target.sources == [tmp_path / "p.c"]
    assert target.library_sources == [FIXPOINT_LIBC / "fixpoint_callbacks.c"]
    assert target.library_sources[0].is_file()
    assert str(target.library_sources[0]) in target.frama_c_args()


FRAMAC = os.environ.get("FRAMAC") or shutil.which("frama-c")


@pytest.mark.skipif(FRAMAC is None or not shutil.which("gdb"), reason="needs Frama-C, gdb and gcc")
def test_comparator_is_analysed_and_sound(tmp_path):
    from fixpoint import soundness
    from fixpoint.cli import extract_one

    (tmp_path / "p.c").write_text(PROGRAM)
    for name, extra in (("plain", {}), ("stubs", {"library": [STUBS]})):
        spec = tmp_path / f"{name}.yaml"
        spec.write_text(yaml.safe_dump({"name": name, "sources": ["p.c"], "machdep": "x86_64", **extra}))
        extract_one(spec, tmp_path / "out", ["eva"], 1, 300)
    plain, stubs = (
        [json.loads(line) for line in (tmp_path / "out" / name / "facts.jsonl").read_text().splitlines()]
        for name in ("plain", "stubs")
    )
    called = {f["function"]: f["called"] for f in stubs if f["kind"] == "function" and f["tool"] == "eva"}
    assert called["cmp"] is True
    assert {f["function"]: f["called"] for f in plain if f["kind"] == "function" and f["tool"] == "eva"}["cmp"] is False
    assert any(f["kind"] == "value" and f["function"] == "cmp" for f in stubs)
    assert all(Path(f["file"]).name == "p.c" for f in stubs)  # nothing mined from the stub file

    for name, violations in (("plain", True), ("stubs", False)):
        result = soundness.check_program(tmp_path / "p.c", tmp_path / "out" / name / "facts.jsonl",
                                         "4\n9 5 7 1\n", "1 1\n")
        assert result.status == "traced_ok"
        assert bool(result.violations) is violations, result.violations
