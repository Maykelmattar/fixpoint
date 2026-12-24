import json
import runpy
import subprocess
import sys
from math import sqrt
from pathlib import Path
from statistics import stdev

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
POWER = ROOT / "scripts/power"
ANALYSIS = POWER / "power_analysis.py"
COLLECT = POWER / "collect.py"


def test_mde() -> None:
    mde = runpy.run_path(str(ANALYSIS))["mde"]
    # Scores 62, 64, 66 have sample SD 2. At 80% power the two-sided
    # noncentral t test requires noncentrality 3.76106 (4 df) or 3.20092 (8 df).
    sd = stdev([62, 64, 66])
    assert mde(sd, 3) == pytest.approx(3.76106 * 2 * sqrt(2 / 3))
    assert mde(sd, 5) == pytest.approx(3.20092 * 2 * sqrt(2 / 5))


def test_sampling_floor() -> None:
    floor = runpy.run_path(str(ANALYSIS))["sampling_floor"]
    assert floor(2732, 0.65, "Acc") == pytest.approx(0.00912536728)
    assert floor(4535, 0.451, "F1") == pytest.approx(0.02156715458)
    assert floor(12, 0.016, "P-C") == pytest.approx(sqrt(0.016 * 0.984 / 12))
    assert floor(12000, 0.9, "MAP@R") is None


def test_power_analysis_accepts_mapr_and_pc(tmp_path: Path) -> None:
    inputs = tmp_path / "inputs.yaml"
    inputs.write_text(yaml.safe_dump([
        {"target": "unixcoder-poj104", "n_test": 12000, "metric": "MAP@R", "seeds": {42: 89.5}},
        {"target": "unixcoder-primevul-pc", "n_test": 12, "metric": "P-C", "seeds": {42: 1.6}},
    ]))
    output = subprocess.check_output([sys.executable, ANALYSIS, inputs], text=True)
    assert "no closed-form floor" in output
    assert "| unixcoder-primevul-pc | 12 | P-C |" in output


def test_seed_42_inputs(tmp_path) -> None:
    # The seed-42 planning inputs (local RTX 2000 Ada runs, before the Kaggle sweep replaced them in
    # docs/reproductions.yaml).
    records = [{"target": t, "seeds": {42: v}} for t, v in [
        ("traced-d2a", 60.7), ("unixcoder-d2a", 60.4), ("traced-devign", 64.6),
        ("unixcoder-devign", 65.8), ("traced-reveal", 45.1), ("unixcoder-reveal", 44.1)]]
    sizes = {"d2a": (618, "Acc"), "devign": (2732, "Acc"), "reveal": (4535, "F1")}
    rows = [
        {"target": r["target"], "n_test": sizes[r["target"].split("-")[1]][0],
         "metric": sizes[r["target"].split("-")[1]][1], "seeds": {42: r["seeds"][42]}}
        for r in records
    ]
    inputs = tmp_path / "power_inputs.yaml"
    inputs.write_text(yaml.safe_dump(rows))
    table = subprocess.check_output([sys.executable, ANALYSIS, str(inputs)], text=True)
    assert table.count("1 seed") == 6
    assert "| traced-devign | 2732 | Acc | 1 seed | — | — | 0.91 |" in table
    assert "| traced-reveal | 4535 | F1 | 1 seed | — | — | 2.16 |" in table


def test_collect_round_trip(tmp_path: Path) -> None:
    for model, task, seed, acc, f1 in [
        ("traced", "devign", 42, 0.63, 0.5),
        ("traced", "devign", 43, 0.65, 0.5),
        ("unixcoder", "reveal", 42, 0.9, 0.44125),
        ("unixcoder", "d2a", 42, 0.604, 0.3),
    ]:
        run = tmp_path / f"{model}-{task}-seed{seed}"
        run.mkdir()
        (run / "score.json").write_text(json.dumps({"task": task, "Acc": acc, "F1": f1}))
        subprocess.run([sys.executable, COLLECT, "--record", run, model, str(seed)], check=True)
    assert json.loads((tmp_path / "unixcoder-reveal-seed42/result.json").read_text()) == {
        "target": "unixcoder-reveal",
        "seeds": {"42": 44.125},
        "explanation": None,
        "used_in_results": False,
    }
    output = tmp_path / "inputs.yaml"
    subprocess.run([sys.executable, COLLECT, "--runs", tmp_path, "--output", output], check=True)
    inputs = {row["target"]: row for row in yaml.safe_load(output.read_text())}
    assert inputs["traced-devign"]["seeds"] == {42: 63, 43: 65}
    assert inputs["unixcoder-reveal"]["seeds"] == {42: 44.125}
    assert inputs["unixcoder-d2a"] == {"target": "unixcoder-d2a", "n_test": 618, "metric": "Acc", "seeds": {42: 60.4}}
    table = subprocess.check_output([sys.executable, ANALYSIS, output], text=True)
    assert "| traced-devign | 2732 | Acc | 1.41 | 4.34 | 2.86 | 0.92 |" in table


def test_collect_preserves_inputs_on_missing_or_duplicate_runs(tmp_path: Path) -> None:
    output = tmp_path / "inputs.yaml"
    output.write_text("original\n")
    command = [sys.executable, COLLECT, "--runs", tmp_path, "--output", output]
    assert subprocess.run(command).returncode != 0
    assert output.read_text() == "original\n"
    for name in ("first", "repeat"):
        run = tmp_path / name
        run.mkdir()
        (run / "result.json").write_text(json.dumps({"target": "traced-d2a", "seeds": {"42": 60.7}}))
    failure = subprocess.run(command, capture_output=True, text=True)
    assert failure.returncode != 0
    assert "Duplicate traced-d2a seed 42" in failure.stderr
    assert output.read_text() == "original\n"


def test_collect_updates_reproductions(tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    for name, target, seed, score in [
        ("traced-devign-seed43", "traced-devign", "43", 65.14),
        ("traced-devign-seed44", "traced-devign", "44", 65.86),
        ("unixcoder-reveal-seed42", "unixcoder-reveal", "42", 44.125),
        ("unixcoder-reveal-seed43", "unixcoder-reveal", "43", 44.96),
    ]:
        run = runs / name
        run.mkdir(parents=True)
        (run / "result.json").write_text(json.dumps({"target": target, "seeds": {seed: score}}))

    reproductions = tmp_path / "reproductions.yaml"
    reproductions.write_text(
        yaml.safe_dump(
            [
                {"target": "traced-d2a", "seeds": {42: 60.7}, "explanation": None, "used_in_results": False},
                {
                    "target": "traced-devign",
                    "seeds": {42: 64.6},
                    "explanation": "docs/decisions/x.md",
                    "used_in_results": True,
                },
                {"target": "unixcoder-d2a", "seeds": {42: 60.4}, "explanation": None, "used_in_results": False},
            ],
            sort_keys=False,
        )
    )
    output = tmp_path / "inputs.yaml"
    command = [sys.executable, COLLECT, "--runs", runs, "--output", output, "--reproductions", reproductions]
    subprocess.run(command, check=True)

    expected = [
        {"target": "traced-d2a", "seeds": {42: 60.7}, "explanation": None, "used_in_results": False},
        {
            "target": "traced-devign",
            "seeds": {43: 65.1, 44: 65.9},
            "explanation": "docs/decisions/x.md",
            "used_in_results": True,
        },
        {"target": "unixcoder-d2a", "seeds": {42: 60.4}, "explanation": None, "used_in_results": False},
        {"target": "unixcoder-reveal", "seeds": {42: 44.1, 43: 45.0}, "explanation": None, "used_in_results": False},
    ]
    assert yaml.safe_load(reproductions.read_text()) == expected
    first_pass = reproductions.read_text()
    subprocess.run(command, check=True)
    assert reproductions.read_text() == first_pass

    inputs = {row["target"]: row for row in yaml.safe_load(output.read_text())}
    assert inputs["traced-devign"]["seeds"] == {43: 65.14, 44: 65.86}
    assert inputs["unixcoder-reveal"]["seeds"] == {42: 44.125, 43: 44.96}

    fresh = tmp_path / "fresh_reproductions.yaml"
    subprocess.run([sys.executable, COLLECT, "--runs", runs, "--output", output, "--reproductions", fresh], check=True)
    assert yaml.safe_load(fresh.read_text()) == [
        {"target": "traced-devign", "seeds": {43: 65.1, 44: 65.9}, "explanation": None, "used_in_results": False},
        {"target": "unixcoder-reveal", "seeds": {42: 44.1, 43: 45.0}, "explanation": None, "used_in_results": False},
    ]


def test_collect_without_reproductions_flag_leaves_docs_untouched(tmp_path: Path) -> None:
    docs_reproductions = ROOT / "docs/reproductions.yaml"
    before_text = docs_reproductions.read_text()
    before_mtime = docs_reproductions.stat().st_mtime_ns

    run = tmp_path / "traced-devign-seed43"
    run.mkdir()
    (run / "result.json").write_text(json.dumps({"target": "traced-devign", "seeds": {"43": 70.0}}))
    output = tmp_path / "inputs.yaml"

    subprocess.run([sys.executable, COLLECT, "--runs", tmp_path, "--output", output], check=True)
    assert docs_reproductions.read_text() == before_text
    assert docs_reproductions.stat().st_mtime_ns == before_mtime


def test_reproductions_match_power_inputs() -> None:
    measured = {r["target"]: r["seeds"] for r in yaml.safe_load((ROOT / "docs/reproductions.yaml").read_text())}
    inputs = yaml.safe_load((ROOT / "configs/power_inputs.yaml").read_text())
    for row in inputs:
        assert measured[row["target"]] == {int(s): round(v, 1) for s, v in row["seeds"].items()}
