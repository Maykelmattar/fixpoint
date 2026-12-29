"""K4-llm's registered analysis (scripts/llm/k4_analysis.py) on synthetic runs."""

import importlib.util
import json
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location("k4_analysis", Path(__file__).resolve().parents[1] / "scripts/llm/k4_analysis.py")
k4 = importlib.util.module_from_spec(spec)
spec.loader.exec_module(k4)

TASKS = [{"id": f"t{i}", "family": "runtime_error" if i % 2 else "value_range",
          "format": "yes_no" if i % 2 else "range", "answer": bool(i % 4 == 1) if i % 2 else [0, i]}
         for i in range(40)]


def write_run(root: Path, scores: dict[str, list[float]], steps=(10, 10), drop=None, repeat=None, finish="stop") -> Path:
    for name, file in k4.POLICIES.items():
        rows = [{"id": t["id"], "family": t["family"], "score": s, "tagged": i % 4 != 0, "answered": i % 8 != 0,
                 "tokens": i, "finish": "length" if i % 10 == 0 else finish if name == "fixpoint" and i == 3 else "stop"}
                for i, (t, s) in enumerate(zip(TASKS, scores[name], strict=True))]
        if drop == name:
            rows = rows[1:]
        if repeat == name:
            rows.append(rows[0])
        (root / file).write_text("".join(json.dumps(r) + "\n" for r in rows))
    for arm, n in zip(("fixpoint", "shuffled"), steps, strict=True):
        (root / arm).mkdir(exist_ok=True)
        history = [{"step": s, "loss": 0.0} for s in range(1, n + 1)] + [{"step": n, "train_runtime": 1.0}]
        (root / arm / "log_history.json").write_text(json.dumps(history))
    (root / "job.log").write_text("=== 2027-01-05T10:00:00 +0s start ===\nlog\n=== 2027-01-05T10:45:00 +2700s done ===\n")
    return root


def scores(v0, fixpoint, shuffled):
    return {"v0": v0, "fixpoint": fixpoint, "shuffled": shuffled}


def test_signal_when_both_differences_are_positive_and_clear(tmp_path):
    result = k4.analyse(write_run(tmp_path, scores([0.0] * 40, [1.0] * 30 + [0.0] * 10, [0.0] * 40)), TASKS)
    assert result["decision"] == "signal"
    for c in result["comparisons"]:
        assert c["delta"] == pytest.approx(0.75) and c["ci95"][0] > 0 and c["p_holm"] < 0.05
    assert result["gpu_hours"] == pytest.approx(0.75)
    assert result["policies"]["fixpoint"]["families"] == {"runtime_error": 0.75, "value_range": 0.75}
    fixpoint = result["policies"]["fixpoint"]
    assert (fixpoint["tagged"], fixpoint["failures"], fixpoint["truncated"], fixpoint["tokens"]) == (0.75, 0.125, 0.1, 19.5)
    assert {k: result["comparisons"][0][k] for k in ("improved", "tied", "regressed")} == {"improved": 30, "tied": 10,
                                                                                        "regressed": 0}


def test_inconclusive_and_no_signal(tmp_path):
    small = [1.0] + [0.0] * 39  # +1/40, an interval reaching zero
    result = k4.analyse(write_run(tmp_path, scores([0.0] * 40, small, [0.0] * 40)), TASKS)
    assert result["decision"] == "inconclusive"
    assert all(c["delta"] > 0 and c["ci95"][0] <= 0 for c in result["comparisons"])
    result = k4.analyse(write_run(tmp_path, scores([0.0] * 40, [1.0] * 40, [1.0] * 40)), TASKS)
    assert result["decision"] == "no signal"  # fixpoint ties shuffled
    assert result["comparisons"][0]["p"] == 1.0
    result = k4.analyse(write_run(tmp_path, scores([0.0] * 40, [0.5] * 40, [0.5] * 38 + [1.0, 1.0])), TASKS)
    assert result["decision"] == "no signal" and result["comparisons"][0]["delta"] < 0
    assert result["comparisons"][0]["regressed"] == 2


def test_graded_tie_is_no_signal(tmp_path):
    # Equal means from different graded scores: the mean difference is float noise, and must count as zero.
    graded = [i / 7 % 1 for i in range(40)]
    rng, hits = __import__("random").Random(0), 0
    for _ in range(50):
        permuted = rng.sample(graded, len(graded))
        diffs = [a - b for a, b in zip(graded, permuted, strict=True)]
        if k4.mean(diffs) != 0:
            hits += 1
            result = k4.analyse(write_run(tmp_path, scores([0.0] * 40, graded, permuted)), TASKS)
            assert result["decision"] == "no signal", result["comparisons"][0]["delta"]
    assert hits  # the noise does occur, so the tolerance is exercised

@pytest.mark.parametrize("kwargs", [{"steps": (10, 9)}, {"drop": "shuffled"}, {"drop": "v0"}, {"repeat": "v0"},
                                    {"finish": "abort"}])
def test_pipeline_failure(tmp_path, kwargs):
    result = k4.analyse(write_run(tmp_path, scores([0.0] * 40, [1.0] * 40, [0.0] * 40), **kwargs), TASKS)
    assert result["decision"] == "pipeline failure" and result["problems"] and "comparisons" not in result
    if kwargs.get("drop") == "shuffled":
        assert set(result["policies"]) == {"v0", "fixpoint"}  # complete policies still get diagnostics


def test_missing_files_and_unknown_ids(tmp_path):
    run = write_run(tmp_path, scores([0.0] * 40, [1.0] * 40, [0.0] * 40))
    (run / "fixpoint" / "log_history.json").unlink()
    (run / "eval-v0.jsonl").write_text("")
    with (run / "eval-shuffled-v10.jsonl").open("a") as f:
        f.write(json.dumps({"id": "stranger", "score": 1.0}) + "\n")
    problems = " | ".join(k4.analyse(run, TASKS)["problems"])
    assert "eval-v0.jsonl: missing or empty" in problems
    assert "ids not in the evaluation set" in problems and "fixpoint: 0 of 10 updates" in problems


def test_registered_eval_set():
    path = Path(__file__).resolve().parents[1] / "tasks/eval.jsonl"
    assert __import__("hashlib").sha256(path.read_bytes()).hexdigest() == k4.EVAL_SHA256
    assert len(k4.read_jsonl(path)) == 564


def test_holm_sign_flip_and_majority():
    assert k4.holm([0.01, 0.04]) == [0.02, 0.04]
    assert k4.holm([0.04, 0.01]) == [0.04, 0.02]
    assert k4.holm([0.6, 0.7]) == [1.0, 1.0]  # 2 x 0.6 caps at 1, and adjusted values never fall
    assert k4.sign_flip([0.0] * 10) == 1.0
    assert k4.sign_flip([1.0] * 20) == pytest.approx(1 / 10_001, abs=5e-4)  # 2/2^20 of draws reach |1|
    majority = k4.majority_scores(TASKS)
    assert majority["runtime_error"] == 0.5  # 10 true, 10 false: "no" (or "yes") is right half the time
    assert 0 <= majority["value_range"] <= 1 and 0 <= majority["all"] <= 1
