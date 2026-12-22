"""scripts/p2/build_tasks.py: quality controls, and the same tasks as `fixpoint tasks --balance`."""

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


def key(item: dict) -> str:
    return json.dumps({k: v for k, v in item.items() if k != "id"}, sort_keys=True)


def test_build_matches_cli_and_applies_quality_controls(tmp_path):
    alpha, beta = (read(FIXTURE / name / "facts.jsonl") for name in ("alpha", "beta"))
    ub = [dict(f) for f in alpha] + [{**next(f for f in alpha if f["kind"] == "statement"), "kind": "property",
                                       "property_kind": "initialization", "status": "Invalid or unreachable"}]
    dead = [{**f, "reachable": False} if f["kind"] == "statement" else f for f in beta]
    facts_root = tmp_path / "facts"
    rows = [place(facts_root, "p1", "alpha", alpha), place(facts_root, "p2", "beta", beta),
            place(facts_root, "p3", "ub", ub), place(facts_root, "p3", "dead", dead),
            {"problem_id": "p4", "submission_id": "missing"}]
    manifest = tmp_path / "kept.jsonl"
    manifest.write_text("".join(json.dumps(r) + "\n" for r in rows))
    out = tmp_path / "tasks"
    subprocess.run([sys.executable, str(ROOT / "scripts/p2/build_tasks.py"), "--manifest", str(manifest),
                    "--facts-root", str(facts_root), "--out", str(out), "--jobs", "2"],
                   check=True, cwd=ROOT, capture_output=True)  # fixture source paths are repository-relative

    status = {r["submission_id"]: r["status"] for r in read(out / "programs.jsonl")}
    assert status == {"alpha": "ok", "beta": "ok", "ub": "definite_ub", "dead": "dead_ratio", "missing": "no_facts"}

    built = [item for shard in sorted(out.glob("tasks-*.jsonl")) for item in read(shard)]
    expected = tasks.generate([FIXTURE / "alpha/facts.jsonl", FIXTURE / "beta/facts.jsonl"], 50, 500, 0, max_share=0.6)
    assert sorted(map(key, built)) == sorted(map(key, expected))
    assert len({item["id"] for item in built}) == len(built)

    card = json.loads((out / "data_card.json").read_text())
    assert card["programs_used"] == 2 and card["tasks"] == len(built)
    for family in card["families"].values():
        if family["majority_baseline"] is not None:
            assert family["majority_baseline"] <= 0.6
    assert not (out / ".work").exists()
    shutil.rmtree(out)
