import ast
import importlib.util
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
CRUXEVAL_X_SH = ROOT / "code-bench/benchmarks/llm/cruxeval_x.sh"
CRUXEVAL_X_SCORE_PY = ROOT / "code-bench/benchmarks/llm/cruxeval_x_score.py"
CRUXEVAL_X_PATCH = ROOT / "code-bench/patches/cruxeval-x.patch"
CRUXEVAL_X_SUBMODULE = ROOT / "code-bench/third_party/cruxeval-x"
SETUP_ENVS_SH = ROOT / "code-bench/scripts/setup_envs.sh"
PLAN_INDEX_YAML = ROOT / "docs/plan_index.yaml"


def _load_scorer():
    spec = importlib.util.spec_from_file_location("cruxeval_x_score", CRUXEVAL_X_SCORE_PY)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


scorer = _load_scorer()


def _make_executable(path: Path, content: str) -> None:
    path.write_text(content, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR)


def test_cruxeval_x_sh_syntax_and_stubbed_commands(tmp_path):
    subprocess.run(["bash", "-n", str(CRUXEVAL_X_SH)], check=True)
    subprocess.run(["bash", "-n", str(SETUP_ENVS_SH)], check=True)

    # Mirror the code-bench layout in tmp_path so cruxeval_x.sh runs unmodified without touching runs/.
    bench_llm = tmp_path / "benchmarks/llm"
    bench_llm.mkdir(parents=True)
    shutil.copy2(CRUXEVAL_X_SH, bench_llm / "cruxeval_x.sh")
    score_calls_log = tmp_path / "score_calls.jsonl"
    # Spy wrapper that logs every scoring invocation and delegates to the real cruxeval_x_score.py.
    (bench_llm / "cruxeval_x_score.py").write_text(
        "import importlib.util, json, sys\n"
        "from pathlib import Path\n"
        f"with open({str(score_calls_log)!r}, 'a', encoding='utf-8') as f:\n"
        "    f.write(json.dumps(sys.argv[1:]) + '\\n')\n"
        f"spec = importlib.util.spec_from_file_location('real_scorer', {str(CRUXEVAL_X_SCORE_PY)!r})\n"
        "mod = importlib.util.module_from_spec(spec)\n"
        "spec.loader.exec_module(mod)\n"
        "raise SystemExit(mod.main())\n",
        encoding="utf-8",
    )

    crux = tmp_path / "third_party/cruxeval-x"
    (crux / "inference").mkdir(parents=True)
    (crux / "datasets/cruxeval_preprocessed").mkdir(parents=True)
    for lang in ("java", "cpp", "cs", "d", "go", "jl", "js", "lua", "php", "pl", "py", "r", "rb", "rkt", "rs",
                 "scala", "sh", "swift", "ts"):
        rows = "".join(json.dumps({"id": i}) + "\n" for i in range(3))
        (crux / f"datasets/cruxeval_preprocessed/{lang}.jsonl").write_text(rows)
    args_log = tmp_path / "infer_call.json"

    # Stub upstream inference/infer_vllm.py: log argv/env and write small upstream-format outputs.
    (crux / "inference/infer_vllm.py").write_text(
        "import ast, json, os, sys\n"
        "from pathlib import Path\n"
        f"Path({str(args_log)!r}).write_text(json.dumps({{\n"
        "    'argv': sys.argv[1:],\n"
        "    'cwd': os.getcwd(),\n"
        "    'VLLM_USE_FLASHINFER_SAMPLER': os.environ.get('VLLM_USE_FLASHINFER_SAMPLER'),\n"
        "}))\n"
        "langs = ast.literal_eval(sys.argv[sys.argv.index('--langs') + 1])\n"
        "out_dir = Path(sys.argv[sys.argv.index('--output_dir') + 1]) / sys.argv[sys.argv.index('--model_name') + 1]\n"
        "out_dir.mkdir(parents=True, exist_ok=True)\n"
        "for lang in langs:\n"
        "    (out_dir / f'{lang}_input.json').write_text(json.dumps([\n"
        "        {'id': 0, 'res': True, 'code': 'ok', 'answer': 'a'},\n"
        "        {'id': 1, 'res': 0},\n"
        "        {'id': 2, 'res': False, 'error': 'Exception', 'error_message': 'fail', 'code': 'bad', 'answer': 'b'},\n"
        "    ]))\n"
        "    (out_dir / f'{lang}_output.json').write_text(json.dumps([\n"
        "        {'id': 0, 'res': True, 'code': 'ok', 'answer': 'a'},\n"
        "        {'id': 1, 'res': 0},\n"
        "        {'id': 2, 'res': True, 'code': 'ok2', 'answer': 'b'},\n"
        "    ]))\n",
        encoding="utf-8",
    )

    # 1. Missing g++ must stop before calling infer_vllm.py with a clear error message.
    bin_no_gpp = tmp_path / "bin_no_gpp"
    bin_no_gpp.mkdir()
    _make_executable(bin_no_gpp / "conda", f"#!/usr/bin/env bash\necho {sys.executable}\n")
    for cmd in ("bash", "dirname", "basename", "mkdir"):
        found = shutil.which(cmd)
        if found:
            (bin_no_gpp / cmd).symlink_to(found)

    fail = subprocess.run(
        ["bash", str(bench_llm / "cruxeval_x.sh"), "codellama/CodeLlama-7b-Instruct-hf", "missing_gpp"],
        env={"PATH": str(bin_no_gpp), "HOME": os.environ.get("HOME", str(tmp_path))},
        capture_output=True,
        text=True,
    )
    assert fail.returncode != 0
    assert "g++" in fail.stderr and "cpp" in fail.stderr
    assert not args_log.exists()

    # 2. With g++ present, default LANGS=cpp runs infer_vllm.py with upstream flags and writes score.json.
    bin_with_gpp = tmp_path / "bin_with_gpp"
    bin_with_gpp.mkdir()
    _make_executable(bin_with_gpp / "conda", f"#!/usr/bin/env bash\necho {sys.executable}\n")
    _make_executable(bin_with_gpp / "g++", "#!/usr/bin/env bash\nexit 0\n")
    env = {**os.environ, "PATH": f"{bin_with_gpp}:{os.environ['PATH']}"}

    ok = subprocess.run(
        ["bash", str(bench_llm / "cruxeval_x.sh"), "codellama/CodeLlama-7b-Instruct-hf", "my_run"],
        env=env,
        capture_output=True,
        text=True,
    )
    assert ok.returncode == 0, f"stderr={ok.stderr}\nstdout={ok.stdout}"
    call = json.loads(args_log.read_text())
    argv = call["argv"]
    assert call["cwd"] == str(crux)
    assert call["VLLM_USE_FLASHINFER_SAMPLER"] == "0"
    assert argv[argv.index("--langs") + 1] == "['cpp']"
    assert argv[argv.index("--model_name") + 1] == "my_run"
    assert argv[argv.index("--model_path") + 1] == "codellama/CodeLlama-7b-Instruct-hf"
    assert argv[argv.index("--tot_data_num") + 1] == "800"
    assert argv[argv.index("--data_root") + 1] == str(crux / "datasets/cruxeval-x")
    assert argv[argv.index("--data_input_output") + 1] == str(crux / "datasets/cruxeval_preprocessed")
    assert argv[argv.index("--example_root") + 1] == str(crux / "datasets/examples")
    assert argv[argv.index("--example_input_output") + 1] == str(crux / "datasets/examples_preprocessed")
    assert argv[argv.index("--output_dir") + 1] == str(tmp_path / "runs/llm/cruxeval-x")

    score_path = tmp_path / "runs/llm/cruxeval-x/my_run/score.json"
    assert score_path.is_file()
    score_calls = [json.loads(line) for line in score_calls_log.read_text(encoding="utf-8").splitlines()]
    assert score_calls[-3:] == [
        ["--format-langs", "--langs", "cpp"],
        ["--check-toolchains", "--langs", "cpp"],
        [
            "--run",
            str(tmp_path / "runs/llm/cruxeval-x/my_run"),
            "--langs",
            "cpp",
            "--cruxeval-x-dir",
            str(crux),
            "--model",
            "codellama/CodeLlama-7b-Instruct-hf",
            "--output",
            str(score_path),
        ],
    ]
    score = json.loads(score_path.read_text())
    assert score["model"] == "codellama/CodeLlama-7b-Instruct-hf"
    assert score["langs"] == ["cpp"]
    assert score["scores"]["cpp"]["input"] == {
        "pass@1": 0.5,
        "pass@1_pct": 50.0,
        "passed": 1,
        "total": 2,
        "skipped": 1,
    }
    assert score["scores"]["cpp"]["output"] == {
        "pass@1": 1.0,
        "pass@1_pct": 100.0,
        "passed": 2,
        "total": 2,
        "skipped": 1,
    }

    # 3. Multiple languages (`LANGS="cpp py"`) passes both in order and averages them.
    _make_executable(bin_with_gpp / "python3", f"#!/usr/bin/env bash\nexec {sys.executable} \"$@\"\n")
    multi = subprocess.run(
        ["bash", str(bench_llm / "cruxeval_x.sh"), "/tmp/local-ckpt"],
        env={**env, "LANGS": "cpp py"},
        capture_output=True,
        text=True,
    )
    assert multi.returncode == 0, f"stderr={multi.stderr}\nstdout={multi.stdout}"
    multi_call = json.loads(args_log.read_text())
    assert multi_call["argv"][multi_call["argv"].index("--langs") + 1] == "['cpp', 'py']"
    assert multi_call["argv"][multi_call["argv"].index("--model_name") + 1] == "local-ckpt"
    assert multi_call["argv"][multi_call["argv"].index("--model_path") + 1] == "/tmp/local-ckpt"
    multi_score = json.loads((tmp_path / "runs/llm/cruxeval-x/local-ckpt/score.json").read_text())
    assert multi_score["langs"] == ["cpp", "py"]
    assert multi_score["average"]["input"] == {"pass@1": 0.5, "pass@1_pct": 50.0, "n_langs": 2}
    assert multi_score["average"]["output"] == {"pass@1": 1.0, "pass@1_pct": 100.0, "n_langs": 2}


def test_parse_langs_all_matches_upstream_script():
    if not (CRUXEVAL_X_SUBMODULE / "script/infer_vllm.bash").is_file():
        pytest.skip("CRUXEval-X submodule is not checked out")
    bash_text = (CRUXEVAL_X_SUBMODULE / "script/infer_vllm.bash").read_text(encoding="utf-8")
    langs_line = next(line for line in bash_text.splitlines() if "--langs" in line)
    upstream_langs = ast.literal_eval(langs_line.split('"')[1])
    assert len(upstream_langs) == 19
    assert scorer.parse_langs("all") == upstream_langs
    assert scorer.parse_langs("cpp,py") == ["cpp", "py"]
    with pytest.raises(ValueError, match="Unknown CRUXEval-X language"):
        scorer.parse_langs("cobol")


def test_cruxeval_x_patch_applies_cleanly_and_is_idempotent(tmp_path, monkeypatch):
    if not (CRUXEVAL_X_SUBMODULE / "inference/infer_vllm.py").is_file():
        pytest.skip("CRUXEval-X submodule is not checked out")

    # Confirm the submodule checkout itself was not modified in place.
    dirty = subprocess.check_output(
        ["git", "-C", str(CRUXEVAL_X_SUBMODULE), "status", "--porcelain"],
        text=True,
    )
    assert dirty == ""

    # Copy the pinned HEAD files into a tmp git repo and test setup_envs.sh's idempotent apply logic.
    work = tmp_path / "cruxeval-x"
    for rel in ("inference/infer_vllm.py", "inference/untils.py"):
        dst = work / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        data = subprocess.check_output(["git", "-C", str(CRUXEVAL_X_SUBMODULE), "show", f"HEAD:{rel}"])
        dst.write_bytes(data)
    subprocess.run(["git", "init", "-q"], cwd=work, check=True)

    # First pass: apply --check succeeds and apply succeeds.
    assert subprocess.run(["git", "apply", "--check", str(CRUXEVAL_X_PATCH)], cwd=work).returncode == 0
    subprocess.run(["git", "apply", str(CRUXEVAL_X_PATCH)], cwd=work, check=True)

    # Second pass (idempotency): forward --check fails, --reverse --check succeeds (matches setup_envs.sh).
    assert subprocess.run(
        ["git", "apply", "--check", str(CRUXEVAL_X_PATCH)],
        cwd=work,
        capture_output=True,
    ).returncode != 0
    assert subprocess.run(["git", "apply", "--reverse", "--check", str(CRUXEVAL_X_PATCH)], cwd=work).returncode == 0

    # Patched infer_vllm.py parses cleanly and includes list stop + --model_path.
    infer_src = (work / "inference/infer_vllm.py").read_text(encoding="utf-8")
    compile(infer_src, "infer_vllm.py", "exec")
    assert 'stop = ["[/ANSWER]"]' in infer_src
    assert "'--model_path'" in infer_src

    # Patched untils.py imports without `simhash` or `openai` installed and maps `py`.
    (work / "MutiPL-E/evaluation/src").mkdir(parents=True)
    (work / "MutiPL-E/evaluation/src/containerized_eval.py").write_text(
        "def eval_string_script(lang, code): return {'status': 'OK', 'stderr': ''}\n",
        encoding="utf-8",
    )
    monkeypatch.setitem(sys.modules, "simhash", None)
    monkeypatch.setitem(sys.modules, "openai", None)
    monkeypatch.delitem(sys.modules, "containerized_eval", raising=False)
    monkeypatch.syspath_prepend(str(work / "MutiPL-E/evaluation/src"))
    spec = importlib.util.spec_from_file_location("patched_untils", work / "inference/untils.py")
    assert spec is not None and spec.loader is not None
    untils_mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(untils_mod)
    assert untils_mod.input_map["py"] == "candidate(????)"
    assert untils_mod.lang_map["py"] == "py"


def test_score_json_from_real_phi1_cpp_output(tmp_path):
    phi1 = CRUXEVAL_X_SUBMODULE / "infer_results/phi-1"
    if not (phi1 / "cpp_input.json").is_file():
        pytest.skip("CRUXEval-X submodule is not checked out")

    out_path = tmp_path / "score.json"
    res = subprocess.run(
        [
            sys.executable,
            str(CRUXEVAL_X_SCORE_PY),
            "--run",
            str(phi1),
            "--langs",
            "cpp",
            "--model",
            "phi-1",
            "--output",
            str(out_path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    data = json.loads(out_path.read_text())
    assert json.loads(res.stdout) == data
    assert data["scores"]["cpp"]["input"]["passed"] == 38
    assert data["scores"]["cpp"]["input"]["total"] == 733
    assert data["scores"]["cpp"]["input"]["skipped"] == 67
    assert data["scores"]["cpp"]["output"]["passed"] == 55
    assert data["scores"]["cpp"]["output"]["total"] == 733
    assert data["scores"]["cpp"]["output"]["skipped"] == 67
    assert data["n_aligned"] == 501
    assert data["aligned_scores"]["cpp"]["input"]["passed"] == 35
    assert data["aligned_scores"]["cpp"]["input"]["total"] == 501


def test_aligned_scores_reproduce_published_phi1_java(tmp_path):
    """The leaderboard's phi-1 Java numbers (2.8 input, 4.6 output) come from the 19-language aligned set."""
    phi1 = CRUXEVAL_X_SUBMODULE / "infer_results/phi-1"
    if not (phi1 / "java_input.json").is_file():
        pytest.skip("CRUXEval-X submodule is not checked out")
    out_path = tmp_path / "score.json"
    subprocess.run(
        [sys.executable, str(CRUXEVAL_X_SCORE_PY), "--run", str(phi1), "--langs", "java",
         "--cruxeval-x-dir", str(CRUXEVAL_X_SUBMODULE), "--output", str(out_path)],
        capture_output=True, text=True, check=True,
    )
    data = json.loads(out_path.read_text())
    assert round(data["aligned_scores"]["java"]["input"]["pass@1_pct"], 1) == 2.8
    assert round(data["aligned_scores"]["java"]["output"]["pass@1_pct"], 1) == 4.6
    assert data["aligned_average"]["output"]["n_langs"] == 1


def test_score_json_executes_cpp_samples_with_gpp(tmp_path):
    if shutil.which("g++") is None:
        pytest.skip("g++ is not installed")
    eval_cpp = CRUXEVAL_X_SUBMODULE / "MutiPL-E/evaluation/src/eval_cpp.py"
    if not eval_cpp.is_file():
        pytest.skip("CRUXEval-X submodule is not checked out")

    # Verify the authors' evaluator uses g++ with -std=c++17.
    assert '"-std=c++17"' in eval_cpp.read_text(encoding="utf-8")

    # Fake upstream outputs in the authors' unevaluated format (one passing, one failing, one skipped).
    cpp_input = [
        {
            "id": 0,
            "code": (
                "#include<assert.h>\n"
                "#include<bits/stdc++.h>\n"
                "long f(long x) { return x + 1; }\n"
                "int main() {\n"
                "    auto candidate = f;\n"
                "    assert(candidate(????) == (5));\n"
                "}\n"
            ),
            "answer": "candidate(4)",
        },
        {
            "id": 1,
            "code": (
                "#include<assert.h>\n"
                "#include<bits/stdc++.h>\n"
                "long f(long x) { return x + 1; }\n"
                "int main() {\n"
                "    auto candidate = f;\n"
                "    assert(candidate(????) == (5));\n"
                "}\n"
            ),
            "answer": "candidate(99)",
        },
        {"id": 2, "res": 0},
    ]
    cpp_output = [
        {
            "id": 0,
            "code": (
                "#include<assert.h>\n"
                "#include<bits/stdc++.h>\n"
                "long f(long x) { return x * 2; }\n"
                "int main() {\n"
                "    auto candidate = f;\n"
                "    assert(candidate(3) == ????);\n"
                "}\n"
            ),
            "answer": "(6)",
        },
        {
            "id": 1,
            "code": (
                "#include<assert.h>\n"
                "#include<bits/stdc++.h>\n"
                "long f(long x) { return x * 2; }\n"
                "int main() {\n"
                "    auto candidate = f;\n"
                "    assert(candidate(3) == ????);\n"
                "}\n"
            ),
            "answer": "(7)",
        },
        {"id": 2, "res": 0},
    ]

    (tmp_path / "cpp_input.json").write_text(json.dumps(cpp_input), encoding="utf-8")
    (tmp_path / "cpp_output.json").write_text(json.dumps(cpp_output), encoding="utf-8")

    out_path = tmp_path / "score.json"
    subprocess.run(
        [
            sys.executable,
            str(CRUXEVAL_X_SCORE_PY),
            "--run",
            str(tmp_path),
            "--langs",
            "cpp",
            "--cruxeval-x-dir",
            str(CRUXEVAL_X_SUBMODULE),
            "--model",
            "fake-cpp-model",
            "--output",
            str(out_path),
        ],
        check=True,
        capture_output=True,
        text=True,
    )

    score = json.loads(out_path.read_text(encoding="utf-8"))
    assert score["benchmark"] == "cruxeval-x"
    assert score["model"] == "fake-cpp-model"
    assert score["scores"]["cpp"]["input"] == {
        "pass@1": 0.5,
        "pass@1_pct": 50.0,
        "passed": 1,
        "total": 2,
        "skipped": 1,
    }
    assert score["scores"]["cpp"]["output"] == {
        "pass@1": 0.5,
        "pass@1_pct": 50.0,
        "passed": 1,
        "total": 2,
        "skipped": 1,
    }
    assert score["average"]["input"] == {"pass@1": 0.5, "pass@1_pct": 50.0, "n_langs": 1}
    assert score["average"]["output"] == {"pass@1": 0.5, "pass@1_pct": 50.0, "n_langs": 1}


def test_plan_index_cruxeval_x_targets_parse_and_have_sources():
    plan = yaml.safe_load(PLAN_INDEX_YAML.read_text(encoding="utf-8"))
    targets = {row["id"]: row for row in plan["reproduction_targets"]}

    assert "base-cruxeval-x" not in targets
    expected_ids = (
        "codellama-7b-instruct-cruxeval-x-cpp-input",
        "codellama-7b-instruct-cruxeval-x-cpp-output",
        "codellama-7b-instruct-cruxeval-x-avg-input",
        "codellama-7b-instruct-cruxeval-x-avg-output",
    )
    for target_id in expected_ids:
        entry = targets[target_id]
        assert entry["model"] == "codellama/CodeLlama-7b-Instruct-hf"
        assert entry["metric"] == "pass@1"
        assert isinstance(entry["source"], str) and "2408.13001" in entry["source"]
        if entry["published"] is None:
            assert isinstance(entry.get("note"), str) and len(entry["note"].strip()) > 20
