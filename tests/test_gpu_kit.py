"""Offline tests for the rented SSH GPU kit (scripts/gpu/*)."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GPU_DIR = ROOT / "scripts/gpu"


def _git(repo: Path, *args: str) -> str:
    return subprocess.check_output(["git", *args], cwd=repo, text=True).strip()


def _init_repo(repo: Path) -> None:
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, "init", "-q", "-b", "main")
    _git(repo, "config", "user.name", "Test")
    _git(repo, "config", "user.email", "test@example.org")


def _write_executable(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)
    path.chmod(0o755)


def test_shell_syntax_and_executable_bits() -> None:
    for name in ("send.sh", "run.sh", "fetch.sh"):
        script = GPU_DIR / name
        assert os.access(script, os.X_OK), f"{script} is not executable"
        subprocess.run(["bash", "-n", str(script)], check=True)


def test_send_copies_clean_repo_excludes_ignored_and_transfers_primevul(tmp_path: Path) -> None:
    src = tmp_path / "repo"
    _init_repo(src)

    tracked = [
        "README.md",
        "src/app.py",
        "code-bench/README.md",
        "code-bench/third_party/cruxeval/data/cruxeval.jsonl",
    ]
    for rel in tracked:
        path = src / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"tracked:{rel}\n")
    _git(src, "add", ".")
    _git(src, "commit", "-qm", "Initial commit")

    excluded = [
        ".venv/bin/python",
        "runs/m1/old.log",
        ".review/report.md",
        "code-bench/data/traced/train.csv",
        "src/__pycache__/app.cpython-312.pyc",
        "node_modules/pkg/index.js",
        "third_party/prime-rl/rl.py",
        ".git/worktrees/other/index",
        ".git/modules/third_party/prime-rl/HEAD",
    ]
    for rel in excluded:
        path = src / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("excluded\n")

    primevul = tmp_path / "primevul"
    primevul.mkdir()
    primevul_files = [
        "primevul_train.jsonl",
        "primevul_valid.jsonl",
        "primevul_test.jsonl",
        "primevul_test_paired.jsonl",
    ]
    for name in primevul_files:
        (primevul / name).write_text(f"{name}\n")
    (primevul / "unrelated.jsonl").write_text("do not copy\n")

    dest = tmp_path / "dest"
    env = {**os.environ, "PRIMEVUL_DIR": str(primevul)}
    res = subprocess.run(
        ["bash", str(GPU_DIR / "send.sh"), str(dest)],
        cwd=src,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    assert "bash scripts/gpu/run.sh all" in res.stdout
    assert (dest / ".git").is_dir()
    for rel in tracked:
        assert (dest / rel).read_text() == f"tracked:{rel}\n"
    for rel in excluded:
        assert not (dest / rel).exists(), f"excluded path was copied: {rel}"
    for name in primevul_files:
        assert (dest / "code-bench/data/primevul" / name).read_text() == f"{name}\n"
    assert not (dest / "code-bench/data/primevul/unrelated.jsonl").exists()

    # Missing PRIMEVUL_DIR skips with a message and still succeeds.
    dest2 = tmp_path / "dest2"
    res2 = subprocess.run(
        ["bash", str(GPU_DIR / "send.sh"), str(dest2)],
        cwd=src,
        env={**os.environ, "PRIMEVUL_DIR": str(tmp_path / "missing_primevul")},
        capture_output=True,
        text=True,
        check=True,
    )
    assert "Skipping PrimeVul" in res2.stdout
    assert not (dest2 / "code-bench/data/primevul").exists()


def test_send_refuses_dirty_tracked_tree(tmp_path: Path) -> None:
    src = tmp_path / "repo"
    _init_repo(src)
    (src / "README.md").write_text("v1\n")
    _git(src, "add", "README.md")
    _git(src, "commit", "-qm", "Initial")

    # Modify a tracked file -> must refuse.
    (src / "README.md").write_text("v2\n")
    dest = tmp_path / "dest"
    res = subprocess.run(
        ["bash", str(GPU_DIR / "send.sh"), str(dest)],
        cwd=src,
        env={**os.environ, "PRIMEVUL_DIR": str(tmp_path / "none")},
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode != 0
    assert "uncommitted changes" in res.stderr
    assert not dest.exists()


def test_send_ignores_task_status_bookkeeping(tmp_path: Path) -> None:
    src = tmp_path / "repo"
    _init_repo(src)
    (src / "agent-tasks").mkdir()
    (src / "agent-tasks/t.md").write_text("status: in_review\n")
    (src / "README.md").write_text("v1\n")
    _git(src, "add", ".")
    _git(src, "commit", "-qm", "Initial")
    (src / "agent-tasks/t.md").write_text("status: done\n")
    dest = tmp_path / "dest"
    subprocess.run(["bash", str(GPU_DIR / "send.sh"), str(dest)], cwd=src,
                   env={**os.environ, "PRIMEVUL_DIR": str(tmp_path / "none")},
                   capture_output=True, text=True, check=True)
    assert (dest / "README.md").read_text() == "v1\n"


def test_fetch_drops_weights_keeps_results_and_runs_collect_and_summary(tmp_path: Path) -> None:
    remote = tmp_path / "remote"
    run_devign = remote / "runs/m1/devign/unixcoder-seed42"
    run_devign.mkdir(parents=True)
    (remote / "runs/revision.txt").write_text("abc123\n")
    (run_devign / "score.json").write_text(json.dumps({"task": "devign", "Acc": 0.654}))
    (run_devign / "result.json").write_text(
        json.dumps({"target": "unixcoder-devign", "seeds": {"42": 65.4}, "explanation": None, "used_in_results": False})
    )
    # Weight/checkpoint files that must be dropped.
    for dropped in (
        "pytorch_model.bin",
        "model.safetensors",
        "optimizer.pt",
        "weights.pth",
        "last.ckpt",
        "checkpoint-100/pytorch_model.bin",
        "checkpoint-100/config.json",
        "global_step200/mp_rank_00_model_states.pt",
    ):
        p = run_devign / dropped
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("weight-bytes")

    run_prime = remote / "runs/m1/primevul/unixcoder-seed123456"
    run_prime.mkdir(parents=True)
    (run_prime / "score.json").write_text(json.dumps({"task": "primevul", "F1": 0.21, "n_test": 100}))
    (run_prime / "result-unixcoder-primevul-f1.json").write_text(
        json.dumps(
            {
                "target": "unixcoder-primevul-f1",
                "n_test": 100,
                "seeds": {"123456": 21.0},
                "explanation": None,
                "used_in_results": False,
            }
        )
    )
    (run_prime / "result-unixcoder-primevul-pc.json").write_text(
        json.dumps(
            {
                "target": "unixcoder-primevul-pc",
                "n_test": 50,
                "seeds": {"123456": 1.6},
                "explanation": None,
                "used_in_results": False,
            }
        )
    )

    crux = remote / "runs/llm/cruxeval/semcoder_1030/monologue_temp0.2_input"
    crux.mkdir(parents=True)
    (crux / "scored_results.json").write_text(json.dumps({"pass_at_1": 62.8, "pass_at_5": 71.0}))

    gens = remote / "code-bench/runs/llm/cruxeval/semcoder_1030/monologue_temp0.2_input"
    gens.mkdir(parents=True)
    (gens / "shard_0_raw.json").write_text("{}")
    (gens / "model.safetensors").write_text("weight-bytes")

    local = tmp_path / "local"
    (local / "configs").mkdir(parents=True)
    (local / "docs").mkdir(parents=True)
    (local / "scripts/power").mkdir(parents=True)
    (local / "scripts/gpu").mkdir(parents=True)
    shutil.copy(ROOT / "docs/plan_index.yaml", local / "docs/plan_index.yaml")
    shutil.copy(ROOT / "configs/m1_encoders.yaml", local / "configs/m1_encoders.yaml")
    shutil.copy(ROOT / "scripts/power/collect.py", local / "scripts/power/collect.py")
    shutil.copy(GPU_DIR / "summary.py", local / "scripts/gpu/summary.py")
    (local / "docs/reproductions.yaml").write_text("[]\n")

    # Stub uv so `uv run python ...` invokes the current test interpreter without uv cache/network.
    bin_dir = tmp_path / "bin"
    _write_executable(
        bin_dir / "uv",
        f"""#!/usr/bin/env bash
set -euo pipefail
if [[ $1 == run && $2 == python ]]; then
  shift 2
  exec "{sys.executable}" "$@"
fi
exit 2
""",
    )
    env = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}"}
    res = subprocess.run(
        ["bash", str(GPU_DIR / "fetch.sh"), str(remote)],
        cwd=local,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )

    local_devign = local / "runs/m1/devign/unixcoder-seed42"
    assert (local_devign / "score.json").is_file()
    assert (local_devign / "result.json").is_file()
    assert (local / "runs/m1/primevul/unixcoder-seed123456/result-unixcoder-primevul-f1.json").is_file()
    assert (local / "runs/m1/primevul/unixcoder-seed123456/result-unixcoder-primevul-pc.json").is_file()
    assert (local / "runs/llm/cruxeval/semcoder_1030/monologue_temp0.2_input/scored_results.json").is_file()
    assert (local / "runs/revision.txt").read_text() == "abc123\n"
    local_gens = local / "code-bench/runs/llm/cruxeval/semcoder_1030/monologue_temp0.2_input"
    assert (local_gens / "shard_0_raw.json").is_file()
    assert not (local_gens / "model.safetensors").exists()

    for dropped in (
        "pytorch_model.bin",
        "model.safetensors",
        "optimizer.pt",
        "weights.pth",
        "last.ckpt",
        "checkpoint-100",
        "global_step200",
    ):
        assert not (local_devign / dropped).exists(), f"weight/checkpoint should be dropped: {dropped}"

    assert (local / "configs/power_inputs.yaml").is_file()
    assert "unixcoder-devign" in (local / "docs/reproductions.yaml").read_text()
    assert "unixcoder-devign" in res.stdout
    assert "65.40" in res.stdout
    assert "semcoder-cruxeval-i" in res.stdout
    assert "62.80" in res.stdout


def test_run_m1_sharding_failure_and_gpu_guard(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    _init_repo(repo)
    (repo / "README.md").write_text("hi\n")
    _git(repo, "add", "README.md")
    _git(repo, "commit", "-qm", "Initial")
    head = _git(repo, "rev-parse", "HEAD")

    bin_dir = tmp_path / "bin"
    calls_file = tmp_path / "calls.txt"
    _write_executable(
        bin_dir / "nvidia-smi",
        """#!/usr/bin/env bash
set -euo pipefail
if [[ ${1:-} == -L ]]; then
  echo "GPU 0: Fake A100 (UUID: GPU-0)"
  echo "GPU 1: Fake A100 (UUID: GPU-1)"
  exit 0
fi
if [[ ${1:-} == --query-compute-apps=* ]]; then
  if [[ ${FAKE_BUSY:-0} == 1 ]]; then
    echo "9999, python, 4096 MiB"
  fi
  exit 0
fi
echo "Fake nvidia-smi table"
""",
    )
    _write_executable(
        bin_dir / "uv",
        f"""#!/usr/bin/env bash
set -euo pipefail
if [[ $* == *"--root"* ]]; then
  echo runs/m1
  exit 0
fi
if [[ $* == *"--list"* ]]; then
  for i in 0 1 2 3 4 5; do
    printf '%d\\tdevign\\tunixcoder\\t%d\\n' "$i" "$((42 + i))"
  done
  exit 0
fi
if [[ $* == *"--index"* ]]; then
  idx="${{@: -1}}"
  printf '%s %s\\n' "${{CUDA_VISIBLE_DEVICES:-unset}}" "$idx" >> "{calls_file}"
  echo "ran index $idx on gpu ${{CUDA_VISIBLE_DEVICES:-unset}}"
  if [[ $idx == "${{FAIL_INDEX:-}}" ]]; then
    echo "simulated failure on $idx" >&2
    exit 1
  fi
  exit 0
fi
echo "unexpected uv args: $*" >&2
exit 2
""",
    )

    base_env = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}"}

    # Active GPU compute process guard refuses unless FORCE=1.
    busy = subprocess.run(
        ["bash", str(GPU_DIR / "run.sh"), "m1"],
        cwd=repo,
        env={**base_env, "FAKE_BUSY": "1"},
        capture_output=True,
        text=True,
        check=False,
    )
    assert busy.returncode != 0
    assert "compute processes" in busy.stderr
    assert not calls_file.exists()

    # Full m1 run across 2 GPUs with index 3 failing.
    res = subprocess.run(
        ["bash", str(GPU_DIR / "run.sh"), "m1"],
        cwd=repo,
        env={**base_env, "FAIL_INDEX": "3"},
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode != 0
    rev = (repo / "runs/revision.txt").read_text()
    assert head in rev
    assert "GPU 0: Fake A100" in rev
    assert "GPU 1: Fake A100" in rev

    invocations = [tuple(line.split()) for line in calls_file.read_text().splitlines()]
    seen_indices = [int(idx) for _, idx in invocations]
    assert sorted(seen_indices) == [0, 1, 2, 3, 4, 5]
    assert len(seen_indices) == len(set(seen_indices))
    for gpu, idx in invocations:
        assert int(gpu) == int(idx) % 2
    for i in range(6):
        assert (repo / f"runs/m1/logs/{i}.log").is_file()
    assert (repo / "runs/m1/failed.txt").read_text().splitlines() == ["3"]

    # INDICES restricts the set and FORCE=1 bypasses the busy guard.
    calls_file.unlink()
    res_subset = subprocess.run(
        ["bash", str(GPU_DIR / "run.sh"), "m1"],
        cwd=repo,
        env={**base_env, "INDICES": "0 4", "FAKE_BUSY": "1", "FORCE": "1"},
        capture_output=True,
        text=True,
        check=True,
    )
    assert res_subset.returncode == 0
    subset_calls = [tuple(line.split()) for line in calls_file.read_text().splitlines()]
    assert sorted(subset_calls) == [("0", "0"), ("0", "4")]
    assert (repo / "runs/m1/failed.txt").read_text().splitlines() == ["3"]

    # Retrying the previously failing index clears it from failed.txt on success.
    calls_file.unlink()
    subprocess.run(
        ["bash", str(GPU_DIR / "run.sh"), "m1"],
        cwd=repo,
        env={**base_env, "INDICES": "3"},
        capture_output=True,
        text=True,
        check=True,
    )
    assert [tuple(line.split()) for line in calls_file.read_text().splitlines()] == [("1", "3")]
    assert not (repo / "runs/m1/failed.txt").exists()


def test_run_semcoder_skips_existing_and_records_failures(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    _init_repo(repo)
    (repo / "README.md").write_text("hi\n")
    _git(repo, "add", "README.md")
    _git(repo, "commit", "-qm", "Initial")

    bin_dir = tmp_path / "bin"
    _write_executable(
        bin_dir / "nvidia-smi",
        """#!/usr/bin/env bash
if [[ ${1:-} == -L ]]; then echo "GPU 0: Fake A100"; exit 0; fi
if [[ ${1:-} == --query-compute-apps=* ]]; then exit 0; fi
echo "Fake nvidia-smi"
""",
    )

    calls_file = tmp_path / "llm_calls.txt"
    _write_executable(
        repo / "code-bench/benchmarks/llm/cruxeval.sh",
        f"""#!/usr/bin/env bash
set -euo pipefail
model=$1
name=$(basename "$model")
mode=${{TASKS%_prediction}}
echo "cruxeval gpu=$CUDA_VISIBLE_DEVICES mono=$MONOLOGUE prec=$PRECISION len=$MAX_LEN task=$TASKS model=$model" >> "{calls_file}"
out="code-bench/runs/llm/cruxeval/$name/monologue_temp0.2_$mode"
mkdir -p "$out"
echo '{{"pass_at_1": 64.0, "pass_at_5": 70.0}}' > "$out/scored_results.json"
""",
    )
    _write_executable(
        repo / "code-bench/benchmarks/llm/livecodebench.sh",
        f"""#!/usr/bin/env bash
set -euo pipefail
model=$1
name=$(basename "$model")
echo "lcb gpu=$CUDA_VISIBLE_DEVICES args=$*" >> "{calls_file}"
if [[ $model == semcoder/semcoder_s_1030 ]]; then
  exit 1
fi
out="code-bench/runs/llm/livecodebench/$name"
mkdir -p "$out"
echo '[{{"pass@1": 59.5}}, {{}}]' > "$out/Scenario.codeexecution_1_0.2_cot_eval.json"
""",
    )

    # Pre-populate one CRUXEval scored output so it must be skipped.
    existing = repo / "code-bench/runs/llm/cruxeval/semcoder_1030/monologue_temp0.2_input"
    existing.mkdir(parents=True)
    (existing / "scored_results.json").write_text(json.dumps({"pass_at_1": 62.5, "pass_at_5": 68.0}))

    env = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}"}
    res = subprocess.run(
        ["bash", str(GPU_DIR / "run.sh"), "semcoder"],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode != 0
    calls = calls_file.read_text().splitlines()
    assert len(calls) == 5
    assert not any("semcoder/semcoder_1030" in c and "input_prediction" in c for c in calls)
    assert all("gpu=0" in c for c in calls)
    assert any(
        "mono=1 prec=fp16 len=4096 task=output_prediction model=semcoder/semcoder_1030" in c for c in calls
    )
    assert any(
        "lcb gpu=0 args=semcoder/semcoder_1030 codeexecution --cot_code_execution --n 1 --stop [/ANSWER] --dtype float16"
        in c
        for c in calls
    )
    assert (repo / "runs/llm/failed.txt").read_text().splitlines() == ["semcoder-s-livecodebench-code-execution"]
    # Existing and newly created scored outputs are mirrored under runs/llm/.
    assert (repo / "runs/llm/cruxeval/semcoder_1030/monologue_temp0.2_input/scored_results.json").is_file()
    assert (repo / "runs/llm/cruxeval/semcoder_s_1030/monologue_temp0.2_output/scored_results.json").is_file()
    assert (repo / "runs/llm/livecodebench/semcoder_1030/Scenario.codeexecution_1_0.2_cot_eval.json").is_file()


def test_summary_prints_encoder_and_semcoder_and_writes_nothing(tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    cb_runs = tmp_path / "code-bench/runs"

    # Encoder target: unixcoder-devign has seeds 42 and 43 present, seed 44 failed (matrix index 17).
    for seed, score in ((42, 65.0), (43, 67.0)):
        d = runs / f"m1/devign/unixcoder-seed{seed}"
        d.mkdir(parents=True)
        (d / "result.json").write_text(json.dumps({"target": "unixcoder-devign", "seeds": {str(seed): score}}))
    (runs / "m1/failed.txt").write_text("17\n")

    # SemCoder CRUXEval in runs/llm/.
    crux = runs / "llm/cruxeval/semcoder_1030/monologue_temp0.2_input"
    crux.mkdir(parents=True)
    (crux / "scored_results.json").write_text(
        json.dumps(
            {
                "raw_generations": {},
                "raw_scored_generations": {},
                "pass_at_1": 62.75,
                "pass_at_5": 70.0,
            }
        )
    )

    # SemCoder-S LiveCodeBench in code-bench/runs/llm/ (fallback path) with exact upstream list format.
    lcb = cb_runs / "llm/livecodebench/semcoder_s_1030"
    lcb.mkdir(parents=True)
    (lcb / "Scenario.codeexecution_1_0.2_cot_eval.json").write_text(
        json.dumps([{"pass@1": 60.5}, {"0": [[True]]}])
    )
    (runs / "llm/failed.txt").write_text("semcoder-cruxeval-o\n")

    reval = cb_runs / "llm/reval/CodeLlama-7b-Instruct-hf"
    reval.mkdir(parents=True)
    (reval / "score.json").write_text(json.dumps({
        "coverage": 55.0, "state": 25.5, "path": 11.0, "output": 62.0, "ic": 4.0, "repeats": 5,
        "std": {"coverage": 0.9, "state": 0.5, "path": 0.2, "output": 0.8, "ic": 0.1},
    }))
    cx = cb_runs / "llm/cruxeval-x/CodeLlama-7b-Instruct-hf"
    cx.mkdir(parents=True)
    (cx / "score.json").write_text(json.dumps({
        "aligned_scores": {"cpp": {"input": {"pass@1_pct": 36.33}, "output": {"pass@1_pct": 35.0}}},
        "scores": {"cpp": {"input": {"pass@1_pct": 99.0}, "output": {"pass@1_pct": 99.0}}},
    }))

    def snapshot() -> dict[str, int]:
        return {str(p.relative_to(tmp_path)): p.stat().st_mtime_ns for p in sorted(tmp_path.rglob("*"))}

    before = snapshot()
    res = subprocess.run(
        [
            sys.executable,
            str(GPU_DIR / "summary.py"),
            "--plan-index",
            str(ROOT / "docs/plan_index.yaml"),
            "--m1-config",
            str(ROOT / "configs/m1_encoders.yaml"),
            "--runs",
            str(runs),
            "--code-bench-runs",
            str(cb_runs),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    assert snapshot() == before

    out = res.stdout
    assert "| id | published | ours | n | missing/failed |" in out
    assert "| unixcoder-devign | 65.3 | 66.00 ± 1.41 | 2 | failed: 44 |" in out
    assert "| semcoder-cruxeval-i | 62.5 | 62.75 | 1 | — |" in out
    assert "| semcoder-s-livecodebench-code-execution | 61.2 | 60.50 | 1 | — |" in out
    assert "Failed m1 runs (runs/m1/failed.txt): 17 (devign/unixcoder/seed44)" in out
    assert "Failed llm runs (runs/llm/failed.txt): semcoder-cruxeval-o" in out
    assert "| codellama-7b-instruct-reval-state | 25.1 | 25.50 ± 0.50 | 5 | — |" in out
    assert "| codellama-7b-instruct-reval-ic | 4.1 | 4.00 ± 0.10 | 5 | — |" in out
    # CRUXEval-X is read from the aligned set, not the all-available diagnostic scores.
    assert "| codellama-7b-instruct-cruxeval-x-cpp-input | 36.0 | 36.33 | 1 | — |" in out
    assert "| codellama-7b-instruct-cruxeval-x-cpp-output | 35.6 | 35.00 | 1 | — |" in out


def test_run_codellama_skips_existing_records_failures_and_keeps_other_entries(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    _init_repo(repo)
    (repo / "README.md").write_text("hi\n")
    _git(repo, "add", "README.md")
    _git(repo, "commit", "-qm", "Initial")
    bin_dir = tmp_path / "bin"
    _write_executable(
        bin_dir / "nvidia-smi",
        """#!/usr/bin/env bash
if [[ ${1:-} == -L ]]; then echo "GPU 0: Fake A100"; exit 0; fi
if [[ ${1:-} == --query-compute-apps=* ]]; then exit 0; fi
echo "Fake nvidia-smi"
""",
    )
    calls_file = tmp_path / "calls.txt"
    _write_executable(
        repo / "code-bench/benchmarks/llm/reval.sh",
        f"""#!/usr/bin/env bash
echo "reval gpu=$CUDA_VISIBLE_DEVICES model=$1" >> "{calls_file}"
exit 1
""",
    )
    _write_executable(
        repo / "code-bench/benchmarks/llm/cruxeval_x.sh",
        f"""#!/usr/bin/env bash
set -euo pipefail
echo "cruxeval-x gpu=$CUDA_VISIBLE_DEVICES langs=$LANGS model=$1" >> "{calls_file}"
mkdir -p code-bench/runs/llm/cruxeval-x/CodeLlama-7b-Instruct-hf
echo '{{}}' > code-bench/runs/llm/cruxeval-x/CodeLlama-7b-Instruct-hf/score.json
""",
    )
    (repo / "runs/llm").mkdir(parents=True)
    (repo / "runs/llm/failed.txt").write_text("semcoder-cruxeval-o\ncodellama-cruxeval-x-cpp\n")
    env = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}"}

    res = subprocess.run(["bash", str(GPU_DIR / "run.sh"), "codellama"], cwd=repo, env=env,
                         capture_output=True, text=True, check=False)
    assert res.returncode != 0
    assert calls_file.read_text().splitlines() == [
        "reval gpu=0 model=codellama/CodeLlama-7b-Instruct-hf",
        "cruxeval-x gpu=0 langs=cpp model=codellama/CodeLlama-7b-Instruct-hf",
    ]
    # The stale CRUXEval-X failure is cleared, the SemCoder entry kept, the REval failure recorded.
    assert (repo / "runs/llm/failed.txt").read_text().splitlines() == ["semcoder-cruxeval-o", "codellama-reval"]

    # Rerun: CRUXEval-X has a score.json and is skipped; REval is retried.
    calls_file.unlink()
    subprocess.run(["bash", str(GPU_DIR / "run.sh"), "codellama"], cwd=repo, env=env,
                   capture_output=True, text=True, check=False)
    assert calls_file.read_text().splitlines() == ["reval gpu=0 model=codellama/CodeLlama-7b-Instruct-hf"]


def test_summary_maps_codellama_run_failures_to_targets(tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    (runs / "llm").mkdir(parents=True)
    (runs / "llm/failed.txt").write_text("codellama-reval\n")
    res = subprocess.run(
        [sys.executable, str(GPU_DIR / "summary.py"), "--plan-index", str(ROOT / "docs/plan_index.yaml"),
         "--m1-config", str(ROOT / "configs/m1_encoders.yaml"), "--runs", str(runs),
         "--code-bench-runs", str(tmp_path / "code-bench/runs")],
        capture_output=True, text=True, check=True,
    )
    missing = next(line for line in res.stdout.splitlines() if line.startswith("Missing runs"))
    assert "codellama-7b-instruct-reval-" not in missing
    assert "codellama-7b-instruct-cruxeval-x-cpp-input" in missing
