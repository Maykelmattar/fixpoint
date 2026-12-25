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
