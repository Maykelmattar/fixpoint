"""scripts/p3/wp_probe.py on a two-function program: a check Eva proves in context and WP cannot prove alone.
The end-to-end test needs Frama-C with Alt-Ergo and Z3."""

import importlib.util
import json
import os
import shutil
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("wp_probe", ROOT / "scripts/p3/wp_probe.py")
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)

FRAMAC = os.environ.get("FRAMAC") or shutil.which("frama-c")
needs_framac = pytest.mark.skipif(FRAMAC is None or not shutil.which("alt-ergo"), reason="needs Frama-C and Alt-Ergo")

PROGRAM = "int get(int *p) { return *p; }\nint main(void) {\n  int x = 1;\n  return get(&x);\n}\n"


def test_repeated_check_counts_once_at_its_weakest():
    row = {"function": "main", "file": "/x/s.c", "line": 3, "property_kind": "signed_overflow", "property": "i + 1 ≤ 9"}
    checks, rows = probe.weakest([{**row, "status": "valid"}, {**row, "status": "unknown"},
                                  {**row, "status": "valid_under_hypotheses"}, {**row, "line": 4, "status": "valid"}])
    assert checks == {probe.key(row): "unknown", probe.key({**row, "line": 4}): "valid"}
    assert rows == {"valid": 2, "unknown": 1, "valid_under_hypotheses": 1}


@needs_framac
def test_context_only_check(tmp_path):
    source = tmp_path / "s.c"
    source.write_text(PROGRAM)
    target = tmp_path / "s.yaml"
    target.write_text(f"name: s\nsources: [{source}]\nwp_timeout: 2\n")
    # Eva, with main's context, proves that `*p` reads a valid int: the Phase 2 fact for that check.
    facts = tmp_path / "facts.jsonl"
    facts.write_text(json.dumps({"tool": "eva", "kind": "property", "function": "get", "file": str(source), "line": 1,
                                 "property_kind": "mem_access", "status": "valid", "property": "\\valid_read(p)"}) + "\n")
    result = probe.run(str(target), str(facts), str(tmp_path / "out"), timeout=300)
    assert result["error"] is None
    # WP alone knows nothing about `get`'s caller, so it cannot prove the read.
    assert result["joint"].get("eva_valid__wp_other") == 1
