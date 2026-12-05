"""MOPSA checks on tests/fixtures/clamp.c; needs Frama-C and MOPSA (FRAMAC, MOPSA or both on PATH)."""

import json
import os
import shutil
from pathlib import Path

import pytest

from fixpoint.cli import extract_one

FIXTURES = Path(__file__).parent / "fixtures"
pytestmark = pytest.mark.skipif(
    not (os.environ.get("FRAMAC") or shutil.which("frama-c")) or not (os.environ.get("MOPSA") or shutil.which("mopsa-c")),
    reason="Frama-C or MOPSA is not installed",
)


def test_mopsa_checks_are_attached_to_eva_functions(tmp_path):
    summary = extract_one(FIXTURES / "clamp.yaml", tmp_path, ["eva", "mopsa"], jobs=2, timeout=600)
    assert "errors" not in summary
    facts = [json.loads(line) for line in (tmp_path / "clamp" / "facts.jsonl").read_text().splitlines()]
    checks = [f for f in facts if f["kind"] == "check"]
    assert checks and all(f["function"] in ("main", "clamp_store") for f in checks)
    # the clamped store table[x] at line 7: MOPSA proves the access safe, as Eva does
    store = [f for f in checks if f["line"] == 7 and f["check"] == "Invalid memory access"]
    assert store and all(f["status"] == "safe" for f in store)
