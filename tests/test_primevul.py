import importlib.util
import json
import random
import subprocess
import sys

import pytest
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
    (tmp_path / "score.json").write_text(json.dumps({"task": "primevul", "n_test": 321, "n_paired": 12, "F1": 0.4, "paired": {"P-C": 0.016}}))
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


def test_power_collect_round_trip_keeps_primevul_sizes(tmp_path):
    spec = importlib.util.spec_from_file_location("power_collect_rt", ROOT / "scripts/power/collect.py")
    collect = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(collect)
    for seed in (1, 2):
        run = tmp_path / "runs" / f"seed{seed}"
        run.mkdir(parents=True)
        (run / "score.json").write_text(json.dumps(
            {"task": "primevul", "n_test": 321, "n_paired": 12, "F1": 0.4, "paired": {"P-C": 0.016 * seed}}))
        collect.record(run, "unixcoder", seed)
    out = tmp_path / "inputs.yaml"
    subprocess.run([sys.executable, str(ROOT / "scripts/power/collect.py"), "--runs", str(tmp_path / "runs"),
                    "--output", str(out)], check=True)
    rows = {row["target"]: row for row in yaml.safe_load(out.read_text())}
    assert rows["unixcoder-primevul-f1"]["n_test"] == 321 and rows["unixcoder-primevul-f1"]["metric"] == "F1"
    assert rows["unixcoder-primevul-pc"]["n_test"] == 12 and rows["unixcoder-primevul-pc"]["metric"] == "P-C"
    assert rows["unixcoder-primevul-pc"]["seeds"] == {1: 1.6, 2: 3.2}


def test_pairs_without_commit_id_fail_loudly():
    rows = [{"target": 1, "pred": 1}, {"target": 0, "pred": 0}]
    with pytest.raises(ValueError, match="row index 0"):
        score.select_pairs(rows, None)


def test_prepare_smoke_keeps_whole_pairs(tmp_path):
    for split, n in (("train", 300), ("valid", 70), ("test", 70), ("test_paired", 40)):
        rows = [{"target": int(i % 2 == 0), "commit_id": f"c{i // 2}", "func": "int f;"} for i in range(n)]
        (tmp_path / f"primevul_{split}.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    subprocess.run([sys.executable, "-I", str(ROOT / "code-bench/benchmarks/primevul/prepare_smoke.py"),
                    "--data", str(tmp_path)], check=True, capture_output=True)
    paired = [json.loads(line) for line in (tmp_path / "smoke/primevul_test_paired.jsonl").read_text().splitlines()]
    assert len(paired) == 32
    assert len(score.select_pairs(paired, None)[0]) == 32
    assert len((tmp_path / "smoke/primevul_train.jsonl").read_text().splitlines()) == 256


def test_colab_job_refuses_seeds_and_names_outside_e2():
    import subprocess
    job = ROOT / "scripts/colab/primevul_job.sh"
    base = {"PATH": "/usr/bin:/bin", "REV": "x", "MODEL": "unixcoder", "OUT_ROOT": "/nonexistent"}
    bad_seed = subprocess.run(["bash", str(job)], env={**base, "NAME": "unixcoder", "SEED": "7"},
                              capture_output=True, text=True)
    assert bad_seed.returncode == 2 and "E2's PrimeVul seeds" in bad_seed.stderr
    bad_name = subprocess.run(["bash", str(job)], env={**base, "NAME": "../x", "SEED": "42"},
                              capture_output=True, text=True)
    assert bad_name.returncode == 2 and "NAME" in bad_name.stderr


def test_train_probe_is_off_by_default_and_stops_before_the_epochs():
    source = (ROOT / "code-bench/benchmarks/primevul/train.py").read_text()
    assert '"--probe-steps", type=int, default=0' in source
    assert source.index("if args.probe_steps:") < source.index("for _ in range(args.epochs):")


def test_colab_job_refuses_unknown_precision_and_defaults_stay_fp32():
    import subprocess
    job = ROOT / "scripts/colab/primevul_job.sh"
    env = {"PATH": "/usr/bin:/bin", "REV": "x", "MODEL": "unixcoder", "OUT_ROOT": "/nonexistent", "NAME": "unixcoder",
           "SEED": "42", "PRECISION": "fp16"}
    bad = subprocess.run(["bash", str(job)], env=env, capture_output=True, text=True)
    assert bad.returncode == 2 and "PRECISION" in bad.stderr
    train = (ROOT / "code-bench/benchmarks/primevul/train.py").read_text()
    assert 'choices=("fp32", "tf32", "bf16"), default="fp32"' in train
    assert '--precision "${PRECISION:-fp32}"' in (ROOT / "code-bench/benchmarks/primevul/run.sh").read_text()
