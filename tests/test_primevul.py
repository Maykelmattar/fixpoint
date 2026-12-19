import importlib.util
import json
import random
import subprocess
from pathlib import Path

ROOT = Path(__file__).parents[1]
SPEC = importlib.util.spec_from_file_location("primevul_score", ROOT / "code-bench/benchmarks/primevul/score.py")
score = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(score)


def test_test_metrics_and_paired_metrics_are_separate():
    rows = [
        {"label": 1, "pred": 1, "score": 0.9, "pair_id": "correct"},
        {"label": 0, "pred": 0, "score": 0.1, "pair_id": "correct"},
        {"label": 1, "pred": 1, "score": 0.8, "pair_id": "v"},
        {"label": 0, "pred": 1, "score": 0.7, "pair_id": "v"},
        {"label": 1, "pred": 0, "score": 0.2, "pair_id": "b"},
        {"label": 0, "pred": 0, "score": 0.1, "pair_id": "b"},
        {"label": 1, "pred": 0, "score": 0.4, "pair_id": "r"},
        {"label": 0, "pred": 1, "score": 0.6, "pair_id": "r"},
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
    rows = [
        {"idx": "a", "label": 1, "commit_id": "x"}, {"idx": "b", "label": 0, "commit_id": "x"},
        {"idx": "c", "label": 0, "commit_id": "y"}, {"idx": "d", "label": 1, "commit_id": "y"},
    ]
    selected, indices = score.select_pairs(rows, 1)
    assert indices == ["a"]
    assert selected == rows[:2]


def test_pair_validation_fails_with_row_index():
    import pytest
    with pytest.raises(ValueError, match="row index 0.*commit_id"):
        score.select_pairs([{"label": 1, "commit_id": "a"}, {"label": 0, "commit_id": "b"}], None)


def test_vds_matches_brute_force_with_ties():
    rng = random.Random(17)
    for _ in range(50):
        rows = [{"label": rng.randrange(2), "pred": 0, "score": rng.randrange(5) / 4} for _ in range(40)]
        positives = sum(row["label"] for row in rows)
        negatives = len(rows) - positives
        if not positives or not negatives:
            continue
        best = 1.0
        for threshold in {row["score"] for row in rows}:
            fp = sum(row["label"] == 0 and row["score"] >= threshold for row in rows)
            tp = sum(row["label"] == 1 and row["score"] >= threshold for row in rows)
            if fp / negatives <= 0.005:
                best = min(best, 1 - tp / positives)
        assert score.score_rows(rows)["VD-S"] == best


def test_power_collect_reads_primevul_test_size(tmp_path):
    spec = importlib.util.spec_from_file_location("power_collect", ROOT / "scripts/power/collect.py")
    collect = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(collect)
    (tmp_path / "score.json").write_text(json.dumps({"task": "primevul", "n_test": 321, "F1": 0.4}))
    collect.record(tmp_path, "model", 7)
    result = json.loads((tmp_path / "result.json").read_text())
    assert result["n_test"] == 321
    aggregated = collect.collect([result])
    assert aggregated[0]["n_test"] == 321


def test_runner_parses_as_bash():
    runner = ROOT / "code-bench/benchmarks/primevul/run.sh"
    result = subprocess.run(["bash", "-n", str(runner)], check=False)
    assert result.returncode == 0
