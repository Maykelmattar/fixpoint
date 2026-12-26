"""The dependence plugin (frama_c/pdg): `prog_data` drops dependencies through libc's hidden state and keeps the
program's own. Needs Frama-C and the built plugin (`dune build` in frama_c/)."""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

FRAMAC = os.environ.get("FRAMAC") or shutil.which("frama-c")
PLUGIN = Path(__file__).resolve().parents[1] / "frama_c/_build/default/pdg/fixpoint_pdg.cmxs"
pytestmark = pytest.mark.skipif(FRAMAC is None or not PLUGIN.is_file(), reason="needs Frama-C and the built plugin")

PROGRAM = """#include <stdio.h>
#include <stdlib.h>
int g;
void show(void) { printf("%d\\n", g); }
int main(void) {
  int x, s = 0, c;
  int *p = &s;
  int *m = malloc(sizeof(int));
  if (scanf("%d", &x) != 1) return 1;
  if (x > 0) printf("YES\\n");
  else printf("NO\\n");
  *p = x;
  g = s;
  show();
  c = getchar();
  c = getchar();
  if (!m) return 1;
  *m = c;
  return *m + s;
}
"""


@pytest.fixture(scope="module")
def deps(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("pdg")
    (tmp / "p.c").write_text(PROGRAM)
    out = tmp / "deps.jsonl"
    subprocess.run([FRAMAC, str(tmp / "p.c"), f"-load-module={PLUGIN}", "-rte", "-then", "-eva",
                    "-fixpoint-pdg", str(out)], check=True, capture_output=True)
    by_line = {}
    for row in map(json.loads, out.read_text().splitlines()):
        if row["fact"] == "dependence" and row["file"].endswith("p.c"):
            entry = by_line.setdefault(row["line"], {"data": set(), "prog_data": set(), "addr": set()})
            for kind in entry:
                entry[kind] |= {line for _, line in row[kind]}
    return by_line


def test_libc_state_dropped(deps):
    # show()'s printf depends on the earlier printf calls, and getchar on scanf and on the other getchar, only
    # through libc's stdout and stdin state.
    assert {10, 11} <= deps[14]["data"] and deps[14]["prog_data"] == {13}
    assert deps[15]["data"] == {9} and not deps[15]["prog_data"]
    assert {9, 15} <= deps[16]["data"] and not deps[16]["prog_data"]


def test_program_memory_kept(deps):
    assert 9 in deps[10]["prog_data"]  # x written by scanf, read by the condition
    assert 9 in deps[12]["prog_data"]  # *p = x reads x
    assert 12 in deps[13]["prog_data"]  # g = s reads s, written through the alias p
    assert 13 in deps[14]["prog_data"]  # show() reads the global g
    assert 16 in deps[18]["prog_data"]  # *m = c reads the second getchar's c
    assert {12, 18} <= deps[19]["prog_data"]  # return reads the malloc'd *m and s


def test_prog_data_is_a_subset(deps):
    for entry in deps.values():
        assert entry["prog_data"] <= entry["data"]


# Implicit zeros: `{0}` and `{1}` leave the rest of the array zero, which Frama-C's PDG does not take as a write.
ZEROS = """#include <stdio.h>
int main(void) {
  int a[8] = {0};
  int b[4] = {1};
  int u, w, n, c;
  if (scanf("%d", &n) != 1) return 1;
  u = a[7];
  w = b[0];
  b[2] = n;
  w += b[2];
  if (n > 0) c = 1;
  for (int i = 0; i < 2; i++)
    u += a[i + 4];
  return u + w + c + b[3];
}
"""


def _deps(tmp, source):
    (tmp / "p.c").write_text(source)
    out = tmp / "deps.jsonl"
    subprocess.run([FRAMAC, str(tmp / "p.c"), f"-load-module={PLUGIN}", "-rte", "-then", "-eva",
                    "-fixpoint-pdg", str(out)], check=True, capture_output=True)
    by_line = {}
    for row in map(json.loads, out.read_text().splitlines()):
        if row["fact"] == "dependence" and row["file"].endswith("p.c"):
            entry = by_line.setdefault(row["line"], {"data": set(), "prog_data": set()})
            for kind in entry:
                entry[kind] |= {line for _, line in row[kind]}
    return by_line


def test_implicit_zeros_depend_on_the_declaration(tmp_path):
    deps = _deps(tmp_path, ZEROS)
    assert deps[7]["prog_data"] == {3}  # a[7] is an implicit zero
    assert deps[8]["prog_data"] == {4}  # b[0] is explicit
    assert deps[10]["prog_data"] == {8, 9}  # b[2] was overwritten exactly: no zero is read
    assert 3 in deps[13]["prog_data"] and 3 not in deps[12]["data"]  # the loop body reads zeros, its header not
    assert 4 in deps[14]["prog_data"]  # b[3] is an implicit zero
    assert 3 not in deps[14]["data"]  # nothing of a is read
    assert all(entry["prog_data"] <= entry["data"] for entry in deps.values())


# strcat and strncat read their destination's string, which the libc specifications' \from clauses leave out.
APPEND = """#include <stdio.h>
#include <string.h>
int main(void) {
  char e[32], f[8] = "x";
  char *q = e;
  if (scanf("%7s", f) != 1) return 1;
  strcpy(e, "ab");
  strcat(q, f);
  strncat(e, "cd", 1);
  printf("%s\\n", e);
  return 0;
}
"""


def test_strcat_reads_its_destination(tmp_path):
    deps = _deps(tmp_path, APPEND)
    assert {5, 6, 7} <= deps[8]["prog_data"]  # q, f and the string strcpy wrote
    assert {7, 8} <= deps[9]["prog_data"]
    assert all(entry["prog_data"] <= entry["data"] for entry in deps.values())


# A callee that writes the caller's array before reading it reads no zero; one that reads it first does.
CALLS = """#include <stdio.h>
int g;
void fill(int *p, int n) { p[3] = n; g = p[3]; }
int sum(int *p) { return p[5]; }
int fill2(int *p, int n) { p[3] = n; return p[3]; }
int main(void) {
  int n;
  if (scanf("%d", &n) != 1) return 1;
  int h[8] = {0};
  fill(h, n);
  int k[8] = {0};
  int r = sum(k);
  int z[8] = {0};
  int q = sum(z) + fill2(z, n);
  return r + q + h[3] + g;
}
"""


def test_calls_read_zeros_only_through_the_callees_operational_inputs(tmp_path):
    deps = _deps(tmp_path, CALLS)
    assert 9 not in deps[10]["data"]  # fill writes p[3] before it reads it
    assert 11 in deps[12]["prog_data"] and 13 not in deps[12]["data"]  # a call in a declaration: sum reads k[5]
    assert 9 not in deps[15]["data"]  # h[3] was written by fill
    assert 13 in deps[14]["prog_data"]  # sum reads z[5]; fill2 writes z[3] first
