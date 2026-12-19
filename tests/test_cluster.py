"""Exercise the Slurm scripts locally, without Slurm, GPUs or real images."""

import json
import os
import runpy
import shutil
import subprocess
import tomllib
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
JOBS = ROOT / "scripts/cluster"


def test_shell_syntax() -> None:
    for path in [*JOBS.glob("*.sbatch"), *JOBS.glob("*.sh")]:
        subprocess.run(["bash", "-n", path], check=True)


def test_missing_site_settings() -> None:
    env = dict(os.environ)
    env.pop("SBATCH_ACCOUNT", None)
    env["SBATCH_PARTITION"] = "gpu"
    result = subprocess.run(["bash", JOBS / "build_images.sbatch"], cwd=ROOT, env=env, capture_output=True, text=True)
    assert result.returncode and "SBATCH_ACCOUNT" in result.stderr


def test_jobs(tmp_path: Path) -> None:
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts/cluster").symlink_to(JOBS)
    shutil.copy(ROOT / "scripts/train.sbatch", tmp_path / "scripts")
    (tmp_path / "tests").symlink_to(ROOT / "tests")
    (tmp_path / "runs").mkdir()
    (tmp_path / "tasks").mkdir()
    (tmp_path / "tasks/eval.jsonl").write_text("held out")
    fake = tmp_path / "apptainer"
    fake.write_text("""#!/bin/bash
set -eu
echo "$@" >> calls
case $1 in
    build) echo image > "$2" ;;
    run)
        case $* in
            *extract*) mkdir runs/m0/clamp; echo facts > runs/m0/clamp/facts.jsonl ;;
            *tasks*) echo tasks > runs/m0/train.jsonl ;;
        esac ;;
esac
""")
    fake.chmod(0o755)
    env = dict(os.environ, SBATCH_ACCOUNT="lab", SBATCH_PARTITION="gpu", FIXPOINT_IMAGES=str(tmp_path / "images"))
    env["PATH"] = f"{tmp_path}:{env['PATH']}"

    def run(job: str, *args: str) -> None:
        subprocess.run(["bash", JOBS / f"{job}.sbatch", *args], env=env, cwd=tmp_path, check=True)

    run("build_images")
    run("extract_clamp")
    (tmp_path / "runs/m0/decontamination.log").write_text("fixture")
    run("smoke_rl")
    pilot = tmp_path / "runs/k4"
    pilot.mkdir()
    for name in ("fixpoint.jsonl", "shuffled.jsonl", "fixpoint.balance.json", "decontamination.log"):
        (pilot / name).write_text("fixture")
    run("k4_rl", "shuffled")
    train, analyzers, extract, version, tasks, smoke, rl = (tmp_path / "calls").read_text().splitlines()
    assert train.endswith("/train.sif containers/train.def")
    assert analyzers.endswith("/analyzers.sif containers/analyzers.def")
    assert "/analyzers.sif extract tests/fixtures/clamp.yaml" in extract
    assert version.endswith("/analyzers.sif frama-c -version")
    assert "tasks runs/m0/clamp/facts.jsonl --balance 0.6" in tasks
    for job in (smoke, rl):
        assert "exec --nv" in job and "/train.sif /app/.venv/bin/rl @ /fixpoint/training/rl.toml" in job
        assert "--no-monitors.prime" in job and "--dry-run" not in job
    assert "@ /fixpoint/training/smoke.toml @ /fixpoint/scripts/cluster/m0.toml" in smoke
    assert "#SBATCH --gres=gpu:2" in (JOBS / "smoke_rl.sbatch").read_text()
    assert tomllib.loads((JOBS / "m0.toml").read_text())["deployment"]["gpus_per_node"] == 2
    assert "@ /fixpoint/experiments/K4-llm/pilot.toml @ /fixpoint/experiments/K4-llm/shuffled.toml" in rl


@pytest.mark.parametrize("name", ["K4-encoder", "K4-llm"])
def test_group(name: str) -> None:
    checker = runpy.run_path(str(ROOT / "scripts/fairness/check_group.py"))
    path = ROOT / "experiments" / name / "group.yaml"
    report = checker["inspect_group"](path)
    assert not report.problems and not report.warnings
    group = yaml.safe_load(path.read_text())
    assert group["seeds"] == [42] and len(group["arms"]) == 2
    for arm in group["arms"]:
        cfg, files = checker["load_config"](path.parent / arm["config"])
        if name == "K4-encoder":
            assert cfg["data"]["num_examples"] == cfg["batch_size"] * cfg["max_steps"]
            assert cfg["reachability_weight"] == (1 if arm["name"] == "fixpoint" else 0)
            assert cfg["benchmarks"]["PrimeVul"]["pairs"] == 100
            assert cfg["benchmarks"]["ReVeal"]["metric"] == "F1"
        else:
            assert [p.name for p in files if p.suffix == ".toml"] == ["rl.toml", "pilot.toml", arm["name"] + ".toml"]
            assert cfg["model"]["name"] == "Qwen/Qwen3-1.7B" and cfg["max_steps"] == 10
            assert cfg["deployment"]["gpus_per_node"] == 2
            assert cfg["data"]["balance"] == 0.6
            source = cfg["orchestrator"]["train"]["source"][0]
            assert source["env"]["taskset"]["tasks_path"] == f"/fixpoint/runs/k4/{arm['name']}.jsonl"
            assert (
                cfg["orchestrator"]["eval"]["source"][0]["env"]["taskset"]["tasks_path"] == "/fixpoint/tasks/eval.jsonl"
            )


def test_pilot_inputs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.syspath_prepend(str(ROOT))
    from scripts.cluster.prepare_k4 import shuffled, training_files

    rows = [{"id": i, "family": "reachability", "answer": i % 2 == 0, "certain": i % 2 == 1} for i in range(10)]
    rows.append({"id": 10, "family": "branch", "answer": [True, False], "certain": True})
    control = shuffled(rows, 42)
    assert control == shuffled(rows, 42) and control != rows
    assert control[-1] == rows[-1]
    assert sum(row["answer"] for row in control[:-1]) == 5
    assert all(dict(a, answer=b["answer"]) == b for a, b in zip(rows, control, strict=True))
    encoder = runpy.run_path(str(ROOT / "experiments/K4-encoder/pretrain.py"))
    selected = encoder["examples"](rows, "reachability", 8, 42)
    assert len({row["id"] for row in selected}) == 8 and sum(row["answer"] for row in selected) == 4

    monkeypatch.chdir(tmp_path)
    (tmp_path / "configs").symlink_to(ROOT / "configs")
    (tmp_path / "tasks").symlink_to(ROOT / "tasks")
    manifest = Path("facts.txt")
    manifest.write_text("out/2048/facts.jsonl\n")
    with pytest.raises(SystemExit, match="evaluation_projects"):
        training_files(manifest)
    manifest.write_text("facts.jsonl\n")
    Path("facts.jsonl").write_text(json.dumps({"target": "semver/semver"}))
    with pytest.raises(SystemExit, match="Held-out"):
        training_files(manifest)


def test_encoder_window() -> None:
    class CharacterTokenizer:
        @staticmethod
        def encode(text: str, add_special_tokens: bool) -> list[str]:
            assert not add_special_tokens
            return list(text)

        @staticmethod
        def build_inputs_with_special_tokens(ids: list[str]) -> list[str]:
            return ["<s>", *ids, "</s>"]

    encode = runpy.run_path(str(ROOT / "experiments/K4-encoder/pretrain.py"))["encode"]
    prompt = "intro\n```c\n  40 | preceding\n  41 | a | b;\n  42 | return;\n```\nquestion"
    for line, first in [(40, "p"), (41, "a"), (42, "r")]:
        inputs, position = encode({"prompt": prompt, "line": line}, CharacterTokenizer(), 10)
        assert len(inputs["input_ids"]) == 10
        assert inputs["input_ids"][position] == first
