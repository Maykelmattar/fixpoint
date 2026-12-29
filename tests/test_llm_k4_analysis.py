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


def write_run(root: Path, scores: dict[str, list[float]], steps=(10, 10), drop=None) -> Path:
    for name, file in k4.POLICIES.items():
        rows = [{"id": t["id"], "family": t["family"], "score": s, "tagged": True, "answered": True,
                 "tokens": 5, "finish": "stop"} for t, s in zip(TASKS, scores[name], strict=True)]
        if drop == name:
            rows = rows[1:]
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


def test_inconclusive_and_no_signal(tmp_path):
    small = [1.0] + [0.0] * 39  # +1/40, an interval reaching zero
    result = k4.analyse(write_run(tmp_path, scores([0.0] * 40, small, [0.0] * 40)), TASKS)
    assert result["decision"] == "inconclusive"
    assert all(c["delta"] > 0 and c["ci95"][0] <= 0 for c in result["comparisons"])
    result = k4.analyse(write_run(tmp_path, scores([0.0] * 40, [1.0] * 40, [1.0] * 40)), TASKS)
    assert result["decision"] == "no signal"  # fixpoint ties shuffled
    assert result["comparisons"][0]["p"] == 1.0


@pytest.mark.parametrize("kwargs", [{"steps": (10, 9)}, {"drop": "shuffled"}, {"drop": "v0"}])
def test_pipeline_failure(tmp_path, kwargs):
    result = k4.analyse(write_run(tmp_path, scores([0.0] * 40, [1.0] * 40, [0.0] * 40), **kwargs), TASKS)
    assert result["decision"] == "pipeline failure" and result["problems"] and "comparisons" not in result


def test_holm_sign_flip_and_majority():
    assert k4.holm([0.01, 0.04]) == [0.02, 0.04]
    assert k4.holm([0.04, 0.01]) == [0.04, 0.02]
    assert k4.holm([0.6, 0.7]) == [1.0, 1.0]  # 2 x 0.6 caps at 1, and adjusted values never fall
    assert k4.sign_flip([0.0] * 10) == 1.0
    assert k4.sign_flip([1.0] * 20) == pytest.approx(1 / 10_001, abs=5e-4)  # 2/2^20 of draws reach |1|
    majority = k4.majority_scores(TASKS)
    assert majority["runtime_error"] == 0.5  # 10 true, 10 false: "no" (or "yes") is right half the time
    assert 0 <= majority["value_range"] <= 1 and 0 <= majority["all"] <= 1
