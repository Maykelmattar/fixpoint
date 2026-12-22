"""scripts/p2/build_tasks.py: quality controls, and the same tasks as `fixpoint tasks --balance`."""

import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path

from fixpoint import tasks

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests/fixtures/balance"


def read(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def place(root: Path, problem: str, submission: str, facts: list[dict]) -> dict:
    folder = root / problem / submission
    folder.mkdir(parents=True)
    (folder / "facts.jsonl").write_text("".join(json.dumps(f) + "\n" for f in facts))
    (folder / "summary.json").write_text(json.dumps({"main": "main"}))
    return {"problem_id": problem, "submission_id": submission}


def build_module():
    spec = importlib.util.spec_from_file_location("build_tasks", ROOT / "scripts/p2/build_tasks.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def key(item: dict) -> str:
    return json.dumps({k: v for k, v in item.items() if k != "id"}, sort_keys=True)


def test_build_matches_cli_and_applies_quality_controls(tmp_path):
    alpha, beta = (read(FIXTURE / name / "facts.jsonl") for name in ("alpha", "beta"))
    statement = next(f for f in alpha if f["kind"] == "statement")
    ub = alpha + [{**statement, "kind": "property", "property_kind": "initialization", "status": "Invalid or unreachable"}]
    stuck = alpha + [{**statement, "kind": "nonterm", "tool": "nonterm"}]
    dead = [{**f, "reachable": False} if f["kind"] == "statement" else f for f in beta]
    facts_root = tmp_path / "facts"
    rows = [place(facts_root, "p1", "alpha", alpha), place(facts_root, "p2", "beta", beta),
            place(facts_root, "p3", "ub", ub), place(facts_root, "p3", "dead", dead),
            place(facts_root, "p3", "stuck", stuck), place(facts_root, "p3", "flagged", beta),
            {"problem_id": "p4", "submission_id": "missing"}]
    soundness = tmp_path / "soundness.json"
    soundness.write_text(json.dumps({"violations": [], "possible_ub": [{"program": "p3/flagged"}]}))
    manifest = tmp_path / "kept.jsonl"
    manifest.write_text("".join(json.dumps(r) + "\n" for r in rows))
    out = tmp_path / "tasks"
    subprocess.run([sys.executable, str(ROOT / "scripts/p2/build_tasks.py"), "--manifest", str(manifest),
                    "--facts-root", str(facts_root), "--out", str(out), "--jobs", "2", "--soundness", str(soundness)],
                   check=True, cwd=ROOT, capture_output=True)  # fixture source paths are repository-relative

    status = {r["submission_id"]: r["status"] for r in read(out / "programs.jsonl")}
    assert status == {"alpha": "ok", "beta": "ok", "ub": "invalid_property", "dead": "dead_ratio", "stuck": "nonterm",
                      "flagged": "e1_flagged", "missing": "no_facts"}

    built = [item for shard in sorted(out.glob("tasks-*.jsonl")) for item in read(shard)]
    clean = build_module().clean
    candidates = [item for name, facts in (("alpha", alpha), ("beta", beta))
                  for item in clean(tasks.generate([FIXTURE / name / "facts.jsonl"], 50, 500, 0), facts)]
    expected, _ = tasks.balance(candidates, 0.6, 0)
    for item in expected:
        del item["id"]
    assert sorted(map(key, built)) == sorted(map(key, expected))
    assert len({item["id"] for item in built}) == len(built)

    card = json.loads((out / "data_card.json").read_text())
    assert card["programs_used"] == 2 and card["tasks"] == len(built)
    for family in card["families"].values():
        assert family["majority_baseline"] is not None
        if family["format"] in ("yes_no", "pair"):  # the balanced families
            assert family["majority_baseline"] <= 0.6
    assert not (out / ".work").exists()
    shutil.rmtree(out)


def test_clean_fixes_reachability_and_drops_conflicting_duplicates():
    clean = build_module().clean
    facts = [{"kind": "statement", "function": "f", "line": 3, "reachable": False},
             {"kind": "statement", "function": "f", "line": 3, "reachable": True}]
    reach = {"family": "reachability", "function": "f", "line": 3, "prompt": "Can line 3 ever execute?",
             "answer": False, "certain": True}
    check = {"family": "runtime_error", "function": "f", "line": 4, "prompt": "Can `i < 10` fail?"}
    out = clean([reach, {**check, "answer": True}, {**check, "answer": False},
                 {**check, "prompt": "Can `j < 10` fail?", "answer": True},
                 {**check, "prompt": "Can `j < 10` fail?", "answer": True}], facts)
    assert out[0]["answer"] is True and out[0]["certain"] is False  # one statement on line 3 is reachable
    assert [item["prompt"] for item in out[1:]] == ["Can `j < 10` fail?"]  # conflict dropped, duplicate merged
