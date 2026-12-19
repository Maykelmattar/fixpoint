import importlib.util
import json
import random
import subprocess
import yaml
from pathlib import Path

ROOT = Path(__file__).parents[1]
SPEC = importlib.util.spec_from_file_location("primevul_score", ROOT / "code-bench/benchmarks/primevul/score.py")
score = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(score)


def test_test_metrics_and_paired_metrics_are_separate():
    rows = [
        {"target": 1, "pred": 1, "score": 0.9, "pair_id": "correct"},
        {"target": 0, "pred": 0, "score": 0.1, "pair_id": "correct"},
        {"target": 1, "pred": 1, "score": 0.8, "pair_id": "v"},
        {"target": 0, "pred": 1, "score": 0.7, "pair_id": "v"},
        {"target": 1, "pred": 0, "score": 0.2, "pair_id": "b"},
        {"target": 0, "pred": 0, "score": 0.1, "pair_id": "b"},
        {"target": 1, "pred": 0, "score": 0.4, "pair_id": "r"},
        {"target": 0, "pred": 1, "score": 0.6, "pair_id": "r"},
    ]
    metrics = score.score_rows(rows)
    assert metrics["Acc"] == 0.5
    assert metrics["Precision"] == 0.5
    assert metrics["Recall"] == 0.5
    assert metrics["F1"] == 0.5
    assert metrics["VD-S"] == 0.5
    assert not any(key.startswith("P-") for key in metrics)
    assert [score.pairwise_metrics(rows)[k] for k in ("P-C", "P-V", "P-B", "P-R")] == [0.25] * 4


def test_selection_validates_file_order_pairs_and_limits():
    import pytest
    rows = [
        {"idx": "a", "target": 1, "commit_id": "x"}, {"idx": "b", "target": 0, "commit_id": "x"},
        {"idx": "c", "target": 0, "commit_id": "y"}, {"idx": "d", "target": 1, "commit_id": "y"},
    ]
    selected, indices = score.select_pairs(rows, 1)
    assert indices == [["a", "b"]]
    assert selected == rows[:2]
    with pytest.raises(ValueError, match="only 2 exist"):
        score.select_pairs(rows, 3)


def test_pair_validation_fails_with_row_index():
    import pytest
    with pytest.raises(ValueError, match="row index 0.*commit_id"):
        score.select_pairs([{"target": 1, "commit_id": "a"}, {"target": 0, "commit_id": "b"}], None)


def test_vds_matches_brute_force_with_ties():
    rng = random.Random(17)
    for _ in range(50):
        rows = [{"target": rng.randrange(2), "pred": 0, "score": rng.randrange(5) / 4} for _ in range(40)]
        positives = sum(row["target"] for row in rows)
        negatives = len(rows) - positives
        if not positives or not negatives:
            continue
        best = 1.0
        for threshold in {row["score"] for row in rows}:
            fp = sum(row["target"] == 0 and row["score"] >= threshold for row in rows)
            tp = sum(row["target"] == 1 and row["score"] >= threshold for row in rows)
            if fp / negatives <= 0.005:
                best = min(best, 1 - tp / positives)
        assert score.score_rows(rows)["VD-S"] == best


def test_power_collect_emits_plan_index_primevul_targets(tmp_path):
    spec = importlib.util.spec_from_file_location("power_collect", ROOT / "scripts/power/collect.py")
    collect = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(collect)
    (tmp_path / "score.json").write_text(json.dumps({"task": "primevul", "n_test": 321, "F1": 0.4, "paired": {"P-C": 0.016}}))
    collect.record(tmp_path, "unixcoder", 7)
    results = [json.loads(path.read_text()) for path in tmp_path.glob("result-*.json")]
    assert {row["target"] for row in results} == {"unixcoder-primevul-f1", "unixcoder-primevul-pc"}
    plan_ids = {row["id"] for row in yaml.safe_load((ROOT / "docs/plan_index.yaml").read_text())["reproduction_targets"]}
    assert {row["target"] for row in results} <= plan_ids
    assert {row["target"]: row["seeds"]["7"] for row in results} == {"unixcoder-primevul-f1": 40.0, "unixcoder-primevul-pc": 1.6}


def test_runner_parses_as_bash():
    runner = ROOT / "code-bench/benchmarks/primevul/run.sh"
    result = subprocess.run(["bash", "-n", str(runner)], check=False)
    assert result.returncode == 0
