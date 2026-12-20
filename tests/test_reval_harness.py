from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import shutil
import socket
import stat
import statistics
import subprocess
import sys
import types

import pytest
import yaml

ROOT = Path(__file__).parents[1]
REVAL_SH = ROOT / "code-bench/benchmarks/llm/reval.sh"
REVAL_SCORE_PY = ROOT / "code-bench/benchmarks/llm/reval_score.py"
REVAL_PATCH = ROOT / "code-bench/patches/reval-vllm.patch"
REVAL_SUBMODULE = ROOT / "code-bench/third_party/REval"
SETUP_ENVS_SH = ROOT / "code-bench/scripts/setup_envs.sh"
PLAN_INDEX = ROOT / "docs/plan_index.yaml"


def _load_reval_score():
    spec = importlib.util.spec_from_file_location("reval_score", REVAL_SCORE_PY)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _copy_pinned_reval_files(dest: Path) -> None:
    use_git_head = (REVAL_SUBMODULE / ".git").exists()
    for rel in ("evaluation.py", "inference.py"):
        target = dest / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        if use_git_head:
            data = subprocess.check_output(["git", "-C", str(REVAL_SUBMODULE), "show", f"HEAD:{rel}"])
        else:
            data = (REVAL_SUBMODULE / rel).read_bytes()
        target.write_bytes(data)


def _write_fake_repeat(
    run_dir: Path,
    info: str,
    *,
    cov_acc: float,
    cov_f1: float,
    state_acc: float,
    path_acc: float,
    output_acc: float,
    ic_score: float,
) -> None:
    gen_root = run_dir / "model_generations"
    sample_records = {
        "coverage": (
            {"task_id": "DREval/0", "generation": [{"input_idx": 0, "results": [{"generated": "YES", "response": True, "expected": True}]}]},
            {"acc": cov_acc, "prec": 0.6, "rec": 0.4, "f1": cov_f1},
        ),
        "state": (
            {"task_id": "DREval/0", "generation": [{"input_idx": 0, "results": [{"generated": "1; int", "eq": True}]}]},
            {"acc": state_acc},
        ),
        "path": (
            {"task_id": "DREval/0", "generation": [{"input_idx": 0, "results": [{"generated": "return x", "response": [2], "expected": [2]}]}]},
            {"acc": path_acc},
        ),
        "output": (
            {"task_id": "DREval/0", "generation": [{"input_idx": 0, "results": [{"generated": "assert f(1) == 2", "pass": True}]}]},
            {"acc": output_acc},
        ),
    }
    for task, (record, metrics) in sample_records.items():
        task_dir = gen_root / f"{task}@{info}"
        task_dir.mkdir(parents=True, exist_ok=True)
        (task_dir / "26-12-20-12-00.jsonl").write_text(
            json.dumps(record) + "\n" + json.dumps(metrics) + "\n"
        )
    logs_dir = run_dir / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    (logs_dir / "consistency.log").write_text(
        f"Load model_generations/coverage@{info}/26-12-20-12-00.jsonl\n"
        f"Consistency score: {ic_score}\n"
    )


def test_reval_patch_applies_cleanly_and_is_idempotent(tmp_path: Path) -> None:
    if not (REVAL_SUBMODULE / "evaluation.py").exists():
        pytest.skip("REval submodule is not checked out")

    copy_dir = tmp_path / "reval"
    _copy_pinned_reval_files(copy_dir)
    subprocess.run(["git", "init", "-q"], cwd=copy_dir, check=True)

    # First apply succeeds cleanly.
    subprocess.run(["git", "apply", "--check", str(REVAL_PATCH)], cwd=copy_dir, check=True)
    subprocess.run(["git", "apply", str(REVAL_PATCH)], cwd=copy_dir, check=True)

    # Re-running the setup_envs.sh idempotent apply logic detects the already-applied patch cleanly.
    check_forward = subprocess.run(["git", "apply", "--check", str(REVAL_PATCH)], cwd=copy_dir)
    assert check_forward.returncode != 0
    subprocess.run(["git", "apply", "--reverse", "--check", str(REVAL_PATCH)], cwd=copy_dir, check=True)

    # Verify patched evaluation.py defers bullet import and includes NumPy 2 np.mat compat.
    ev_src = (copy_dir / "evaluation.py").read_text()
    assert "\nfrom bullet import Bullet, Input\n" not in ev_src
    assert "        from bullet import Bullet, Input\n" in ev_src
    assert 'if not hasattr(np, "mat"):' in ev_src

    # Verify patched inference.py routes port configs to VllmClientModel even if model_id contains "gpt",
    # and skips streaming chunks with empty choices.
    saved = {k: sys.modules.get(k) for k in ("backoff", "pandas", "dotenv", "reval_patched_inference")}
    try:
        backoff_mod = types.ModuleType("backoff")
        backoff_mod.expo = object()
        backoff_mod.on_exception = lambda *a, **kw: (lambda fn: fn)
        sys.modules["backoff"] = backoff_mod
        sys.modules["pandas"] = types.ModuleType("pandas")
        dotenv_mod = types.ModuleType("dotenv")
        dotenv_mod.load_dotenv = lambda *a, **kw: None
        sys.modules["dotenv"] = dotenv_mod

        spec = importlib.util.spec_from_file_location("reval_patched_inference", copy_dir / "inference.py")
        assert spec is not None and spec.loader is not None
        inf = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(inf)

        m = inf.Model.new(model_id="local-gpt-7b", port=8000, mock=True, temp=0.8, prompt_type="direct")
        assert isinstance(m, inf.VllmClientModel)
        assert m.max_new_tokens == 256
        assert m.info == "local-gpt-7b_direct_temp0.8"

        chunk_empty = types.SimpleNamespace(choices=[])
        chunk_text = types.SimpleNamespace(choices=[types.SimpleNamespace(text="YES")])
        chunk_none = types.SimpleNamespace(choices=[types.SimpleNamespace(text=None)])
        m._model = "local-gpt-7b"
        m.client = types.SimpleNamespace(
            completions=types.SimpleNamespace(create=lambda **kw: [chunk_empty, chunk_text, chunk_none, chunk_empty])
        )
        assert m.infer("prompt") == "YES"
    finally:
        for k, v in saved.items():
            if v is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = v


def test_reval_score_from_fake_upstream_output(tmp_path: Path) -> None:
    reval_score = _load_reval_score()
    info = "CodeLlama-7b-Instruct-hf_direct_temp0.8"

    _write_fake_repeat(
        tmp_path / "run_1",
        info,
        cov_acc=0.55,
        cov_f1=0.47,
        state_acc=0.25,
        path_acc=0.10,
        output_acc=0.62,
        ic_score=4.0,
    )
    _write_fake_repeat(
        tmp_path / "run_2",
        info,
        cov_acc=0.57,
        cov_f1=0.49,
        state_acc=0.27,
        path_acc=0.12,
        output_acc=0.64,
        ic_score=4.4,
    )

    out_path = tmp_path / "score.json"
    res = subprocess.run(
        [
            sys.executable,
            "-I",
            str(REVAL_SCORE_PY),
            "--run",
            str(tmp_path),
            "--model",
            "codellama/CodeLlama-7b-Instruct-hf",
            "--name",
            "CodeLlama-7b-Instruct-hf",
            "--prompt-type",
            "direct",
            "--temp",
            "0.8",
            "--info",
            info,
            "--output",
            str(out_path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    data = json.loads(out_path.read_text())
    assert json.loads(res.stdout) == data
    assert data["task"] == "reval"
    assert data["repeats"] == 2
    assert data["max_tokens"] == 256
    assert data["coverage"] == pytest.approx(56.0)
    assert data["coverage_f1"] == pytest.approx(48.0)
    assert data["state"] == pytest.approx(26.0)
    assert data["path"] == pytest.approx(11.0)
    assert data["output"] == pytest.approx(63.0)
    assert data["ic"] == pytest.approx(4.2)
    assert data["avg"] == pytest.approx((56.0 + 26.0 + 11.0 + 63.0) / 4.0)
    assert data["std"]["coverage"] == pytest.approx(statistics.stdev([55.0, 57.0]))
    assert data["std"]["ic"] == pytest.approx(statistics.stdev([4.0, 4.4]))
    assert len(data["runs"]) == 2

    # Single-run directory layout also parses cleanly.
    single = reval_score.score_run(tmp_path / "run_1", info=info)
    assert single["repeats"] == 1
    assert single["coverage"] == pytest.approx(55.0)
    assert single["ic"] == pytest.approx(4.0)
    assert single["std"]["coverage"] == 0.0


def _setup_stub_workspace(tmp_path: Path):
    bench_llm = tmp_path / "benchmarks/llm"
    bench_llm.mkdir(parents=True)
    shutil.copy2(REVAL_SH, bench_llm / "reval.sh")
    shutil.copy2(REVAL_SCORE_PY, bench_llm / "reval_score.py")

    reval_dir = tmp_path / "third_party/REval"
    (reval_dir / "data").mkdir(parents=True)
    (reval_dir / "prompts").mkdir(parents=True)
    (reval_dir / "evaluation.py").write_text("# stub target\n")

    logs_dir = tmp_path / "stub_logs"
    logs_dir.mkdir()
    vllm_log = logs_dir / "vllm_call.json"
    vllm_pid_file = logs_dir / "vllm.pid"
    eval_calls_dir = logs_dir / "eval_calls"
    eval_calls_dir.mkdir()

    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()

    fake_vllm = fake_bin / "fake_vllm"
    fake_vllm.write_text(
        f"#!{sys.executable}\n"
        "import http.server, json, os, signal, socketserver, sys\n"
        "from pathlib import Path\n"
        f"Path({str(vllm_log)!r}).write_text(json.dumps({{'argv': sys.argv[1:], 'flashinfer': os.environ.get('VLLM_USE_FLASHINFER_SAMPLER')}}))\n"
        f"Path({str(vllm_pid_file)!r}).write_text(str(os.getpid()))\n"
        "port = int(sys.argv[sys.argv.index('--port') + 1])\n"
        "class H(http.server.BaseHTTPRequestHandler):\n"
        "    def do_GET(self):\n"
        "        self.send_response(200)\n"
        "        self.end_headers()\n"
        "        self.wfile.write(b'{\"data\":[{\"id\":\"stub\"}]}')\n"
        "    def log_message(self, *a):\n"
        "        pass\n"
        "socketserver.TCPServer.allow_reuse_address = True\n"
        "srv = socketserver.TCPServer(('127.0.0.1', port), H)\n"
        "def stop(*_a):\n"
        "    sys.exit(0)\n"
        "signal.signal(signal.SIGTERM, stop)\n"
        "signal.signal(signal.SIGINT, stop)\n"
        "srv.serve_forever()\n"
    )
    fake_vllm.chmod(fake_vllm.stat().st_mode | stat.S_IXUSR)

    fake_python = fake_bin / "fake_python"
    fake_python.write_text(
        f"#!{sys.executable}\n"
        "import json, os, subprocess, sys\n"
        "from pathlib import Path\n"
        "if any(a.endswith('reval_score.py') for a in sys.argv[1:]):\n"
        f"    sys.exit(subprocess.call([{sys.executable!r}, *sys.argv[1:]]))\n"
        "cfg_path = Path(sys.argv[sys.argv.index('-i') + 1])\n"
        "cfg = json.loads(cfg_path.read_text())\n"
        "task = cfg['task']\n"
        "cwd = Path.cwd()\n"
        "assert (cwd / 'data').is_symlink(), 'data symlink missing'\n"
        "assert (cwd / 'prompts').is_symlink(), 'prompts symlink missing'\n"
        "fail_task = os.environ.get('STUB_FAIL_TASK')\n"
        "if fail_task == task:\n"
        "    print(f'intentional failure on {task}', file=sys.stderr)\n"
        "    sys.exit(7)\n"
        f"calls_dir = Path({str(eval_calls_dir)!r})\n"
        "seq = f'{cwd.name}_{task}_{os.getpid()}.json'\n"
        "(calls_dir / seq).write_text(json.dumps({'argv': sys.argv[1:], 'cwd': str(cwd), 'cfg': cfg}))\n"
        "info = f\"{cfg['model_id']}_{cfg['prompt_type']}_temp{cfg['temp']}\"\n"
        "if task == 'consistency':\n"
        "    for t in ('coverage', 'state', 'path', 'output'):\n"
        "        assert list((cwd / 'model_generations' / f'{t}@{info}').glob('*.jsonl')), f'missing {t} output before consistency'\n"
        "    print('Consistency score: 4.14')\n"
        "else:\n"
        "    out_dir = cwd / 'model_generations' / f'{task}@{info}'\n"
        "    out_dir.mkdir(parents=True, exist_ok=True)\n"
        "    metrics = {'coverage': {'acc': 0.5562, 'prec': 0.6, 'rec': 0.4, 'f1': 0.4718}, 'state': {'acc': 0.2508}, 'path': {'acc': 0.1083}, 'output': {'acc': 0.6264}}[task]\n"
        "    rec = {'task_id': 'DREval/0', 'generation': [{'input_idx': 0, 'results': []}]}\n"
        "    (out_dir / '26-12-20-12-00.jsonl').write_text(json.dumps(rec) + '\\n' + json.dumps(metrics) + '\\n')\n"
    )
    fake_python.chmod(fake_python.stat().st_mode | stat.S_IXUSR)

    fake_conda = fake_bin / "conda"
    fake_conda.write_text(
        "#!/usr/bin/env bash\n"
        'if [[ "$*" == *"which python"* ]]; then\n'
        f'  echo "{fake_python}"\n'
        'elif [[ "$*" == *"which vllm"* ]]; then\n'
        f'  echo "{fake_vllm}"\n'
        "else\n"
        '  echo "unexpected conda call: $*" >&2\n'
        "  exit 2\n"
        "fi\n"
    )
    fake_conda.chmod(fake_conda.stat().st_mode | stat.S_IXUSR)

    return bench_llm / "reval.sh", fake_bin, vllm_log, vllm_pid_file, eval_calls_dir


def test_reval_sh_builds_server_and_eval_commands_and_stops_server(tmp_path: Path) -> None:
    subprocess.run(["bash", "-n", str(REVAL_SH)], check=True)
    subprocess.run(["bash", "-n", str(SETUP_ENVS_SH)], check=True)

    reval_sh, fake_bin, vllm_log, vllm_pid_file, eval_calls_dir = _setup_stub_workspace(tmp_path)
    port = _free_port()
    env = {
        **os.environ,
        "PATH": f"{fake_bin}:{os.environ['PATH']}",
        "PORT": str(port),
        "SERVER_TIMEOUT": "15",
    }

    res = subprocess.run(
        ["bash", str(reval_sh), "codellama/CodeLlama-7b-Instruct-hf"],
        env=env,
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0, f"stderr={res.stderr}\nstdout={res.stdout}"

    # Verify vLLM server command matches paper/wrapper settings.
    vllm_call = json.loads(vllm_log.read_text())
    assert vllm_call["flashinfer"] == "0"
    assert vllm_call["argv"] == [
        "serve",
        "codellama/CodeLlama-7b-Instruct-hf",
        "--served-model-name",
        "CodeLlama-7b-Instruct-hf",
        "--dtype",
        "auto",
        "--port",
        str(port),
        "--tensor-parallel-size",
        "1",
        "--gpu-memory-utilization",
        "0.9",
    ]

    # Verify server was stopped by the EXIT trap.
    pid = int(vllm_pid_file.read_text().strip())
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)

    # Verify all 5 tasks were invoked in each of the default 5 repeats with the expected config.
    calls = [json.loads(p.read_text()) for p in eval_calls_dir.glob("*.json")]
    assert len(calls) == 25
    for r in range(1, 6):
        r_calls = [c for c in calls if Path(c["cwd"]).name == f"run_{r}"]
        assert {c["cfg"]["task"] for c in r_calls} == {"coverage", "state", "path", "output", "consistency"}
        for c in r_calls:
            assert c["argv"][0].endswith("third_party/REval/evaluation.py")
            assert c["argv"][1] == "run"
            assert c["argv"][2] == "-i"
            assert c["cfg"]["prompt_type"] == "direct"
            assert c["cfg"]["temp"] == 0.8
            assert c["cfg"]["port"] == port
            assert c["cfg"]["model_id"] == "CodeLlama-7b-Instruct-hf"
            assert c["cfg"]["model_path"] == "codellama/CodeLlama-7b-Instruct-hf"
            assert c["cfg"]["num_gpus"] == 1
            assert c["cfg"]["gpu_ordinals"] == [0]

    # Verify score.json written by reval_score.py.
    score_path = tmp_path / "runs/llm/reval/CodeLlama-7b-Instruct-hf/score.json"
    score = json.loads(score_path.read_text())
    assert score["repeats"] == 5
    assert score["coverage"] == pytest.approx(55.62)
    assert score["coverage_f1"] == pytest.approx(47.18)
    assert score["state"] == pytest.approx(25.08)
    assert score["path"] == pytest.approx(10.83)
    assert score["output"] == pytest.approx(62.64)
    assert score["ic"] == pytest.approx(4.14)
    assert score["avg"] == pytest.approx(38.5425)


def test_reval_sh_cot_max_len_and_cleanup_on_failure(tmp_path: Path) -> None:
    reval_sh, fake_bin, vllm_log, vllm_pid_file, _ = _setup_stub_workspace(tmp_path)
    port = _free_port()
    env = {
        **os.environ,
        "PATH": f"{fake_bin}:{os.environ['PATH']}",
        "PORT": str(port),
        "REPEATS": "1",
        "PROMPT_TYPE": "cot",
        "MAX_LEN": "4096",
        "CONCURRENT": "0",
        "STUB_FAIL_TASK": "path",
        "SERVER_TIMEOUT": "15",
    }
    res = subprocess.run(
        ["bash", str(reval_sh), "codellama/CodeLlama-7b-Instruct-hf", "cl7b-cot"],
        env=env,
        capture_output=True,
        text=True,
    )
    assert res.returncode != 0

    vllm_call = json.loads(vllm_log.read_text())
    assert "--max-model-len" in vllm_call["argv"]
    assert vllm_call["argv"][vllm_call["argv"].index("--max-model-len") + 1] == "4096"

    # Server must still be stopped by the EXIT trap on failure.
    pid = int(vllm_pid_file.read_text().strip())
    with pytest.raises(ProcessLookupError):
        os.kill(pid, 0)


def test_plan_index_reval_targets() -> None:
    plan = yaml.safe_load(PLAN_INDEX.read_text())
    targets = {row["id"]: row for row in plan["reproduction_targets"]}
    assert "base-reval" not in targets

    expected = {
        "codellama-7b-instruct-reval-coverage": ("REval Coverage", "Acc", 55.6),
        "codellama-7b-instruct-reval-state": ("REval State", "Acc", 25.1),
        "codellama-7b-instruct-reval-path": ("REval Path", "Acc", 10.8),
        "codellama-7b-instruct-reval-output": ("REval Output", "Acc", 62.6),
        "codellama-7b-instruct-reval-ic": ("REval IC", "IC", 4.1),
    }
    model_id = "codellama/CodeLlama-7b-Instruct-hf"
    if (REVAL_SUBMODULE / "model_list.txt").exists():
        listed = [line.split(",")[0].strip() for line in (REVAL_SUBMODULE / "model_list.txt").read_text().splitlines() if line.strip()]
        assert model_id in listed

    for tid, (benchmark, metric, published) in expected.items():
        assert tid in targets
        row = targets[tid]
        assert row["benchmark"] == benchmark
        assert row["model"] == model_id
        assert row["metric"] == metric
        assert row["published"] == published
        assert row["source"]
        assert "Table III" in row["source"]
        assert "2403.16437" in row["source"]


def test_numpy2_matrix_compat_preserves_matrix_type() -> None:
    np = pytest.importorskip("numpy")
    # Sanity check for the exact NumPy 2 compatibility snippet carried by reval-vllm.patch.
    if hasattr(np, "mat"):
        pytest.skip("Running on NumPy 1.x where np.mat exists natively")
    assert hasattr(np, "asmatrix")
    orig_float = np.matrix.__float__
    try:
        np.mat = np.asmatrix

        def _matrix_float(self):
            if self.size == 1:
                return float(self.item())
            return orig_float(self)

        np.matrix.__float__ = _matrix_float
        m = np.mat([[2, 1], [1, 2]])
        ysum = np.sum(m, axis=0)
        xsum = np.sum(m, axis=1)
        assert type(ysum) is np.matrix
        assert float(ysum * xsum) == pytest.approx(18.0)
    finally:
        np.matrix.__float__ = orig_float
        delattr(np, "mat")
