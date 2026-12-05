"""End-to-end extraction on tests/fixtures/clamp.c; needs Frama-C (FRAMAC or frama-c on PATH)."""

import json
import os
import shutil
from pathlib import Path

import pytest

from fixpoint.cli import extract_one

FIXTURES = Path(__file__).parent / "fixtures"
pytestmark = pytest.mark.skipif(
    not (os.environ.get("FRAMAC") or shutil.which("frama-c")), reason="Frama-C is not installed"
)


@pytest.fixture(scope="module")
def facts(tmp_path_factory):
    out = tmp_path_factory.mktemp("out")
    summary = extract_one(FIXTURES / "clamp.yaml", out, ["eva", "wp"], jobs=2, timeout=600)
    return summary, [json.loads(line) for line in (out / "clamp" / "facts.jsonl").read_text().splitlines()]


def find(facts, **fields):
    return [f for f in facts if all(f.get(k) == v for k, v in fields.items())]


def test_clamped_index_is_in_bounds(facts):
    _, all_facts = facts
    [index] = find(all_facts, kind="value", function="clamp_store", lval="x", line=7, when="before")
    assert (index["parsed"]["min"], index["parsed"]["max"]) == (0, 9)
    bounds = find(all_facts, kind="property", tool="eva", property_kind="index_bound", line=7)
    assert bounds and all(f["status"] == "valid" for f in bounds)


def test_impossible_branch_is_found(facts):
    _, all_facts = facts
    [condition] = find(all_facts, kind="condition", function="main", cond="sum < 0")
    assert condition["can_be_true"] is False and condition["can_be_false"] is True
    [dead] = find(all_facts, kind="statement", function="main", text="never = 1;")
    assert dead["reachable"] is False


def test_loop_and_dependencies(facts):
    _, all_facts = facts
    [loop] = find(all_facts, kind="loop", function="main")
    assert loop["iterations"] > 0
    [bound] = find(all_facts, kind="loop_bound", function="main")
    assert (bound["line"], bound["max_iterations"]) == (13, 5)
    [deps] = find(all_facts, kind="dependencies", function="clamp_store")
    assert "\\result FROM x" in deps["dependencies"]
    assert "table" in deps["outputs"]


def test_wp_proves_the_index_without_context(facts):
    _, all_facts = facts
    bounds = find(all_facts, kind="property", tool="wp", property_kind="index_bound", line=7)
    assert bounds and all(f["status"] in ("valid", "valid_under_hypotheses") for f in bounds)


def test_nonterm_finds_the_endless_loop(tmp_path):
    extract_one(FIXTURES / "spin.yaml", tmp_path, ["eva"], jobs=1, timeout=600)
    all_facts = [json.loads(line) for line in (tmp_path / "spin" / "facts.jsonl").read_text().splitlines()]
    nonterm = find(all_facts, kind="nonterm")
    assert find(nonterm, function="spin", line=5, verdict="non-terminating", statement="loop")
    assert not find(nonterm, function="main", verdict="non-terminating")
