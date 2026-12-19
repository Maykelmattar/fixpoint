import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("m1_encoders", ROOT / "scripts/cluster/m1_encoders.py")
m1 = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(m1)


def test_matrix_order_and_list():
    rows = m1.matrix()
    assert len(rows) == 63
    assert rows[0] == ("poj104", "traced", 42)
    assert rows[-1] == ("primevul", "unixcoder", 43)
    subprocess.run([sys.executable, str(ROOT / "scripts/cluster/m1_encoders.py"), "--list"], check=True,
                   cwd=ROOT, capture_output=True, text=True)
    output = subprocess.run([sys.executable, str(ROOT / "scripts/cluster/m1_encoders.py"), "--list"], check=True,
                            cwd=ROOT, capture_output=True, text=True).stdout.splitlines()
    assert len(output) == 63
    assert output[0] == "0\tpoj104\ttraced\t42"
    assert output[-1] == "62\tprimevul\tunixcoder\t43"


def test_record_and_collect_matrix_targets(tmp_path):
    spec = importlib.util.spec_from_file_location("power_collect", ROOT / "scripts/power/collect.py")
    collector = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(collector)

    score_data = {
        "poj104": {"MAP@R": 0.8}, "devign": {"Acc": 0.7}, "reveal": {"F1": 0.6},
        "d2a": {"Acc": 0.9}, "reveal-full": {"F1": 0.5},
        "primevul": {"F1": 0.4, "n_test": 10, "paired": {"P-C": 0.3}, "n_paired": 5},
    }
    expected = {
        "poj104": ["unixcoder-poj104"], "devign": ["unixcoder-devign"], "reveal": ["unixcoder-reveal"],
        "d2a": ["unixcoder-d2a"], "reveal-full": ["unixcoder-reveal-full"],
        "primevul": ["unixcoder-primevul-f1", "unixcoder-primevul-pc"],
    }
    records = []
    for task, values in score_data.items():
        run = tmp_path / task
        run.mkdir()
        (run / "score.json").write_text(json.dumps({"task": task, **values}))
        collector.record(run, "unixcoder", 42)
        targets = expected[task]
        paths = [run / (f"result-{target}.json" if task == "primevul" else "result.json") for target in targets]
        assert all(path.exists() for path in paths)
        records.extend(json.loads(path.read_text()) for path in paths)
    collected = collector.collect(records)
    assert {row["target"] for row in collected} == {target for targets in expected.values() for target in targets}
    plan = yaml.safe_load((ROOT / "docs/plan_index.yaml").read_text())
    published = {entry["id"] for entry in plan["reproduction_targets"] if entry.get("published") is not None}
    produced = {row["target"] for row in collected}
    assert {"unixcoder-poj104", "unixcoder-devign", "unixcoder-reveal", "unixcoder-reveal-full"} <= produced
    assert {"unixcoder-poj104", "unixcoder-devign", "unixcoder-reveal"} <= published
    assert produced & published <= {entry["id"] for entry in plan["reproduction_targets"]}


def test_full_reveal_score_name_and_shell_syntax():
    run_script = (ROOT / "code-bench/benchmarks/traced/run.sh").read_text()
    score_script = (ROOT / "code-bench/benchmarks/traced/score.py").read_text()
    assert "score_name=reveal-full" in run_script
    full = run_script[run_script.index("REVEAL_SPLIT:-carved} == full ]]; then\n    eval_args=()"):]
    full = full[:full.index("\n  fi\n")]
    assert "eval_args=()" in full and "test_func" not in full  # no selection, never validates on test
    assert "--load_best_model_at_end" not in full and "data/traced/vul_detect/$dir/valid_func.csv" in full
    assert 'env.update({"SEED": str(seed), "REVEAL_SPLIT": split})' in (ROOT / "scripts/cluster/m1_encoders.py").read_text()
    launcher = (ROOT / "scripts/cluster/m1_encoders.py").read_text()
    for key in ("SMOKE", "DEVICE", "PAIRS", "CLONE_BATCH"):
        assert f'"{key}"' in launcher
    assert "score.stat().st_size > 0" in launcher
    assert "if not all(path.is_file() for path in expected)" in launcher
    assert 'args.name or args.task' in score_script
    for script in (ROOT / "scripts/cluster/m1_encoders.sbatch", ROOT / "code-bench/benchmarks/traced/run.sh"):
        subprocess.run(["bash", "-n", str(script)], check=True)


def test_full_reveal_targets_are_separately_labeled():
    plan = yaml.safe_load((ROOT / "docs/plan_index.yaml").read_text())
    targets = {row["id"]: row for row in plan["reproduction_targets"]}
    expected = {
        "traced-reveal-full": ("TRACED", 50.4),
        "unixcoder-reveal-full": ("UniXcoder", 47.4),
        "codebert-reveal-full": ("CodeBERT", 47.3),
        "graphcodebert-reveal-full": ("GraphCodeBERT", 46.6),
    }
    for key, (model, score) in expected.items():
        assert targets[key]["benchmark"] == "ReVeal (full train, diagnostic)"
        assert targets[key]["model"] == model and targets[key]["published"] is None  # never a pass/fail badge
        assert str(score) in targets[key]["note"]
