"""scripts/p2/build_tasks.py: quality controls, and the same tasks as `fixpoint tasks --balance`."""

import importlib.util
import json
import shutil
import subprocess
import sys
from collections import Counter
from pathlib import Path

from fixpoint import meaning, tasks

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
    bracket = tmp_path / "bracket.c"  # reads a line with %[^\n]: Frama-C's scanf model writes only its first char
    bracket.write_text('#include <stdio.h>\nint main(void){char s[9]; scanf("%8[^\\n]", s); return s[1];}\n')
    scanf = [{**f, "path": str(bracket)} if f.get("path") else f for f in beta]
    facts_root = tmp_path / "facts"
    rows = [place(facts_root, "p1", "alpha", alpha), place(facts_root, "p2", "beta", beta),
            place(facts_root, "p3", "ub", ub), place(facts_root, "p3", "dead", dead),
            place(facts_root, "p3", "stuck", stuck), place(facts_root, "p3", "flagged", beta),
            place(facts_root, "p3", "scanf", scanf),
            {"problem_id": "p4", "submission_id": "missing"}]
    soundness = tmp_path / "soundness.json"
    soundness.write_text(json.dumps({"violations": [], "possible_ub": [{"program": "p3/flagged"}]}))
    manifest = tmp_path / "kept.jsonl"
    manifest.write_text("".join(json.dumps(r) + "\n" for r in rows))
    out = tmp_path / "tasks"
    subprocess.run([sys.executable, str(ROOT / "scripts/p2/build_tasks.py"), "--manifest", str(manifest),
                    "--facts-root", str(facts_root), "--out", str(out), "--jobs", "2", "--soundness", str(soundness)],
                   check=True, cwd=ROOT, capture_output=True, text=True)  # fixture source paths are repository-relative

    status = {r["submission_id"]: r["status"] for r in read(out / "programs.jsonl")}
    assert status == {"alpha": "ok", "beta": "ok", "ub": "invalid_property", "dead": "dead_ratio", "stuck": "nonterm",
                      "flagged": "e1_flagged", "scanf": "unmodelled_scanf", "missing": "no_facts"}

    built = [item for shard in sorted(out.glob("tasks-*.jsonl")) for item in read(shard)]
    clean = build_module().clean
    candidates = []
    for name, facts in (("alpha", alpha), ("beta", beta)):
        kept, _ = meaning.select(clean(tasks.generate([FIXTURE / name / "facts.jsonl"], 10**9, 500, 0), facts))
        assert max(Counter(item["family"] for item in kept).values()) <= 50  # so the per-family cap keeps them all
        candidates += kept
    assert all(item["reason"] for item in candidates)
    expected, _ = tasks.balance(candidates, 0.6, 0)
    for item in expected:
        del item["id"]
    assert sorted(map(key, built)) == sorted(map(key, expected))
    assert len({item["id"] for item in built}) == len(built)

    card = json.loads((out / "data_card.json").read_text())
    assert card["programs_used"] == 2 and card["tasks"] == len(built)
    assert card["questions_dropped"]  # the fixtures ask some questions without a reason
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


def test_unmodelled_scanf_formats():
    unmodelled = build_module().unmodelled_scanf
    assert unmodelled('scanf("%[^\\n]", s);') and unmodelled('fscanf(f, "%5c", s);') and unmodelled('sscanf(t, "%10[a-z]", s)')
    assert not unmodelled('scanf("%s %d %c", s, &n, &c);') and not unmodelled('printf("%5c", c);')


def test_mopsa_proofs_make_runtime_answers_certain(tmp_path):
    alpha = read(FIXTURE / "alpha" / "facts.jsonl")
    unknown = [{**f, "status": "unknown"} if f["kind"] == "property" and f.get("tool") == "eva" else f for f in alpha]
    lines = sorted({(f["file"], f["line"], f["property_kind"]) for f in unknown if f["kind"] == "property"})
    facts_root, mopsa_root = tmp_path / "facts", tmp_path / "mopsa"
    rows = [place(facts_root, "p1", name, [{**f, "target": name} for f in unknown])
            for name in ("proved", "failed", "missing", "unsound")]
    (mopsa_root / "p1/proved").mkdir(parents=True)
    (mopsa_root / "p1/proved/checks.json").write_text(json.dumps(
        [{"tool": "mopsa", "kind": "check", "function": None, "file": file, "line": line, "check": "Division by zero",
          "rte_kinds": [kind], "status": "safe", "message": ""} for file, line, kind in lines]))
    (mopsa_root / "p1/unsound").mkdir(parents=True)  # assumptions: its checks, even all safe, prove nothing
    (mopsa_root / "p1/unsound/unsound.json").write_text(json.dumps([{"message": "ignoring unsupported format"}]))
    (mopsa_root / "p1/failed").mkdir(parents=True)
    (mopsa_root / "p1/failed/error.txt").write_text("RuntimeError('mopsa-c failed')")
    (mopsa_root / "run.json").write_text(json.dumps({"version": "1.2"}))
    manifest = tmp_path / "kept.jsonl"
    manifest.write_text("".join(json.dumps(r) + "\n" for r in rows))
    out = tmp_path / "tasks"
    subprocess.run([sys.executable, str(ROOT / "scripts/p2/build_tasks.py"), "--manifest", str(manifest),
                    "--facts-root", str(facts_root), "--out", str(out), "--jobs", "1", "--balance", "0",
                    "--mopsa-root", str(mopsa_root)], check=True, cwd=ROOT, capture_output=True, text=True)
    programs = {r["submission_id"]: r["mopsa"] for r in read(out / "programs.jsonl")}
    assert programs == {"proved": "ran", "failed": "failed", "missing": "missing", "unsound": "unsound"}
    runtime = [t for shard in sorted(out.glob("tasks-*.jsonl")) for t in read(shard) if t["family"] == "runtime_error"]
    proved = [t for t in runtime if t["target"].endswith("proved")]
    others = [t for t in runtime if not t["target"].endswith("proved")]
    assert proved and others
    assert all(t["answer"] is False and t["certain"] and t["proved_by"] == ["mopsa"] for t in proved)
    assert all(t["answer"] is True and not t["certain"] and t["proved_by"] == [] for t in others)
    card = json.loads((out / "data_card.json").read_text())
    assert card["mopsa_programs"] == {"ran": 1, "failed": 1, "missing": 1, "unsound": 1}
    assert card["runtime_error_proved_by"] == {"mopsa": len(proved), "none": len(others)}
    assert "MOPSA 1.2 proofs from 1 of the programs used (unsound run 1" in (out / "data_card.md").read_text()


def test_mopsa_proves_only_the_kinds_it_checks_like_eva(tmp_path):
    """MOPSA checks an access against the whole object and not a negative shift operand or INT_MIN % -1: its safe
    checks must not settle index_bound, shift or signed_overflow written with `/`."""
    kinds = [("index_bound", "x < 10"), ("shift", "0 ≤ x"), ("signed_overflow", "x / 2 ≤ 2147483647"),
             ("signed_overflow", "x + 1 ≤ 2147483647"), ("division_by_zero", "x != 0")]
    alpha = read(FIXTURE / "alpha" / "facts.jsonl")
    props = [f for f in alpha if f["kind"] == "property" and f.get("tool") == "eva"]
    swap = {id(f): kinds[i % len(kinds)] for i, f in enumerate(props)}
    facts = [{**f, "status": "unknown", "property_kind": swap[id(f)][0], "property": swap[id(f)][1]}
             if id(f) in swap else f for f in alpha]
    facts_root, mopsa_root = tmp_path / "facts", tmp_path / "mopsa"
    rows = [place(facts_root, "p1", "proved", [{**f, "target": "proved"} for f in facts])]
    (mopsa_root / "p1/proved").mkdir(parents=True)
    (mopsa_root / "p1/proved/checks.json").write_text(json.dumps(
        [{"tool": "mopsa", "kind": "check", "function": None, "file": f["file"], "line": f["line"], "check": "x",
          "rte_kinds": [swap[id(f)][0]], "status": "safe", "message": ""} for f in props]))
    manifest = tmp_path / "kept.jsonl"
    manifest.write_text("".join(json.dumps(r) + "\n" for r in rows))
    out = tmp_path / "tasks"
    subprocess.run([sys.executable, str(ROOT / "scripts/p2/build_tasks.py"), "--manifest", str(manifest),
                    "--facts-root", str(facts_root), "--out", str(out), "--jobs", "1", "--balance", "0",
                    "--mopsa-root", str(mopsa_root)], check=True, cwd=ROOT, capture_output=True, text=True)
    runtime = [t for shard in sorted(out.glob("tasks-*.jsonl")) for t in read(shard) if t["family"] == "runtime_error"]
    settled = {(t["prompt"].split("check `")[-1].split("`")[0], t["certain"]) for t in runtime}
    assert settled == {("x < 10", False), ("0 ≤ x", False), ("x / 2 ≤ 2147483647", False),
                       ("x + 1 ≤ 2147483647", True), ("x != 0", True)}


def test_mopsa_compare_counts_and_lists_definite_errors():
    spec = importlib.util.spec_from_file_location("mopsa_compare", ROOT / "scripts/p2/mopsa_compare.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    eva = [{"kind": "property", "tool": "eva", "file": "/x/a.c", "line": n, "property_kind": "signed_overflow",
            "status": status, "property": f"p{n}"} for n, status in ((1, "unknown"), (2, "valid"), (3, "unknown"))]
    check = {"kind": "check", "file": "a.c", "rte_kinds": ["signed_overflow", "unsigned_overflow"], "message": "m"}
    checks = [{**check, "line": 1, "status": "safe"}, {**check, "line": 2, "status": "error"},
              {**check, "line": 3, "status": "safe"}, {**check, "line": 3, "status": "warning"}]
    counts, inspect = module.compare(eva, checks)
    assert counts == {("eva_unknown", "mopsa_safe"): 1, ("eva_valid", "mopsa_error"): 1,
                      ("eva_unknown", "mopsa_warning"): 1}
    assert [(x["line"], x["mopsa_errors"]) for x in inspect] == [(2, ["m"])]


def test_mopsa_timeout_kills_the_wrapped_process(tmp_path):
    """A timeout must kill what a wrapper script started, not only the wrapper (mopsa-c runs mopsa.exe)."""
    import subprocess
    import time

    import pytest

    from fixpoint import mopsa

    pidfile = tmp_path / "child.pid"
    wrapper = tmp_path / "wrapper.sh"
    wrapper.write_text(f"#!/bin/sh\nsleep 30 &\necho $! > {pidfile}\nwait\n")
    wrapper.chmod(0o755)
    with open(tmp_path / "log", "w") as log, pytest.raises(subprocess.TimeoutExpired):
        mopsa.run_group([str(wrapper)], log, timeout=1)
    child = int(pidfile.read_text())
    time.sleep(0.2)
    with pytest.raises(ProcessLookupError):
        import os
        os.kill(child, 0)


def test_mopsa_report_from_an_earlier_run_is_removed(tmp_path, monkeypatch):
    """mopsa-c does not truncate its report; run_mopsa must delete an older one so a shorter report parses."""
    import pytest

    from fixpoint import mopsa
    from fixpoint.spec import Target

    report = tmp_path / "mopsa.json"
    report.write_text('{"success": true, "checks": []}' + " " * 200 + '"tail of a longer, older report"}')
    fake = tmp_path / "mopsa-c"
    fake.write_text(f"#!/bin/sh\nprintf '{{\"success\": false}}' 1<> {report}\n")  # writes in place, like mopsa-c
    fake.chmod(0o755)
    monkeypatch.setenv("MOPSA", str(fake))
    target = Target(name="t", sources=[])
    with pytest.raises(RuntimeError, match="mopsa-c failed"):  # parsed: success false, not a JSON error
        mopsa.run_mopsa(target, tmp_path, timeout=10)


def test_mopsa_settles_only_lines_that_hold_whole_statements():
    """Eva puts a statement's alarms on its first line, MOPSA each check on its own line: `s = p[0] +` / `q[n];`
    has Eva's `\\valid_read(q + n)` on line 1 and MOPSA's check of q[n] on line 2."""
    from fixpoint.tasks import mopsa_settles

    source = ["  s = p[0] +", "      q[n];", "  t = r[k]; // done (really)", "  for (i = 0; i < n; i++) {",
              "  f(a,", "  if (x) y = 10 / d; else {", '  printf("%d)\\n", z);']
    assert not mopsa_settles("mem_access", "\\valid_read(q + n)", source, 1)
    assert mopsa_settles("mem_access", "\\valid_read(r + k)", source, 3)
    assert mopsa_settles("signed_overflow", "i + 1 ≤ 2147483647", source, 4)
    assert not mopsa_settles("mem_access", "\\valid_read(a)", source, 5)
    assert mopsa_settles("division_by_zero", "d ≢ 0", source, 6)
    assert mopsa_settles("signed_overflow", "z + 1 ≤ 2147483647", source, 7)  # a parenthesis inside a literal
    init = ["  int b[2] = { p[0], p[1] }, c[2] = {", "      q[n], 0 };", "  } else {", "  do {"]
    assert not mopsa_settles("mem_access", "\\valid_read(q + n)", init, 1)  # a brace initializer goes on
    assert mopsa_settles("signed_overflow", "i + 1 ≤ 2147483647", init, 3)
    assert mopsa_settles("signed_overflow", "i + 1 ≤ 2147483647", init, 4)
    assert not mopsa_settles("index_bound", "k < 10", source, 3)
    assert not mopsa_settles("signed_overflow", "a / b ≤ 2147483647", source, 3)
    const = ["const int c = 1;", "  *p = 2;"]  # MOPSA lets a write to a const object pass
    assert not mopsa_settles("mem_access", "\\valid(p)", const, 2)
    assert mopsa_settles("mem_access", "\\valid_read(p)", const, 2)


def test_mopsa_corpus_moves_cached_results_with_assumptions_to_unsound(tmp_path):
    sys.path.insert(0, str(ROOT / "scripts/p2"))
    import mopsa_corpus

    for name, found in (("sound", []), ("assumed", [{"message": "qsort stub does not update the array argument"}])):
        out = tmp_path / name
        out.mkdir()
        (out / "checks.json").write_text("[]")
        (out / "mopsa.json").write_text(json.dumps({"success": True, "assumptions": found, "checks": []}))
    assert mopsa_corpus.one(tmp_path / "no.yaml", tmp_path / "sound", 1) == ("sound", False)
    assert mopsa_corpus.one(tmp_path / "no.yaml", tmp_path / "assumed", 1) == ("unsound", False)
    assert not (tmp_path / "assumed/checks.json").exists() and (tmp_path / "assumed/unsound.json").is_file()
    assert mopsa_corpus.one(tmp_path / "no.yaml", tmp_path / "assumed", 1) == ("unsound", False)
