from contextlib import contextmanager
import importlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import types

import pytest

ROOT = Path(__file__).parents[1]
CRUXEVAL_SH = ROOT / "code-bench/benchmarks/llm/cruxeval.sh"
CRUXEVAL_SEMCODER_PY = ROOT / "code-bench/benchmarks/llm/cruxeval_semcoder.py"
CRUXEVAL_SUBMODULE = ROOT / "code-bench/third_party/cruxeval"
LCB_SUBMODULE = ROOT / "code-bench/third_party/LiveCodeBench"
LCB_PATCH = ROOT / "code-bench/patches/livecodebench-semcoder.patch"


def _load_cruxeval_semcoder():
    spec = importlib.util.spec_from_file_location("cruxeval_semcoder", CRUXEVAL_SEMCODER_PY)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


cruxeval_semcoder = _load_cruxeval_semcoder()
extract = cruxeval_semcoder.extract
make_input_prompt = cruxeval_semcoder.make_input_prompt
make_output_prompt = cruxeval_semcoder.make_output_prompt


def _upstream_annotate(code: str) -> str:
    # Verbatim from ARiSE-Lab/SemCoder@edc4ad39 experiments/cruxeval_prompts.py
    # and Robin-Y-Ding/LiveCodeBench@95141a6c lcb_runner/prompts/code_execution.py.
    code = code.split("\n")
    for i, line in enumerate(code, 1):
        if line.strip() != "":
            code[i-1] = f"{line} # [L{i + 4}]"
    code = "\n".join(code)
    return code


ANNOTATION_CASES = [
    "def f(x):\n    return x + 1",
    "def f(x):\n    return x + 1\n",
    "def f(x):\n\n    y = x + 1\n   \n    return y",
    "\ndef f(x):\n    return x\n",
    "def f(s):\n    if s == 'a':\n        return 'b'\n    return s\n",
]


def test_cruxeval_semcoder_prompt_verbatim_quirks():
    code = "def f(x):\n    return x + 1"
    assert make_input_prompt(code, "2") == (
        "Deduce the Semantic Constraints: You are given a Python program and its expected output. Find one input "
        "such that executing the program with the input leads to the given output. Complete the assertion with one "
        "such input in between [ANSWER] and [/ANSWER].\nPYTHON]\n"
        "def f(x):\n    return x + 1\nassert f(??) == 2\n[/PYTHON]\n\n[MONOLOGUE]\n"
    )
    assert make_input_prompt("def f(s):\n    return s + '!'", "'hi!'") == (
        "Deduce the Semantic Constraints: You are given a Python program and its expected output. Find one input "
        "such that executing the program with the input leads to the given output. Complete the assertion with one "
        "such input in between [ANSWER] and [/ANSWER].\nPYTHON]\n"
        'def f(s):\n    return s + "!"\nassert f(??) == "hi!"\n[/PYTHON]\n\n[MONOLOGUE]\n'
    )
    assert make_output_prompt(code, "'hi'") == (
        "Simulate the Execution: You are given a Python function and an assertion containing a function input. "
        "Complete the assertion containing the execution output corresponding to the given input in [ANSWER] and "
        "[/ANSWER] tags.\n[PYTHON]\n"
        "def f(x): # [L5]\n    return x + 1 # [L6]\n"
        'assert f("hi") == ??\n[/PYTHON]\n[MONOLOGUE]\n'
    )


@pytest.mark.parametrize("code", ANNOTATION_CASES)
def test_cruxeval_semcoder_line_labels_match_upstream(code):
    expected_code = _upstream_annotate(code.replace("'", '"'))
    expected = (
        "Simulate the Execution: You are given a Python function and an assertion containing a function input. "
        "Complete the assertion containing the execution output corresponding to the given input in [ANSWER] and "
        "[/ANSWER] tags.\n[PYTHON]\n"
        f'{expected_code}\nassert f("arg") == ??\n[/PYTHON]\n[MONOLOGUE]\n'
    )
    assert make_output_prompt(code, "'arg'") == expected


def test_cruxeval_default_prompts_unchanged(monkeypatch):
    prompts_py = CRUXEVAL_SUBMODULE / "prompts.py"
    if not prompts_py.exists():
        pytest.skip("CRUXEval submodule is not checked out")
    cruxeval_dir = str(CRUXEVAL_SUBMODULE)
    before_modules = dict(sys.modules)
    monkeypatch.syspath_prepend(cruxeval_dir)
    sys.modules.pop("prompts", None)
    try:
        prompts = importlib.import_module("prompts")
        code = "def f(x):\n    return x + 1"
        direct_out = prompts.make_direct_output_prompt((code, "1"))
        direct_in = prompts.make_direct_input_prompt((code, "2"))
        cot_out = prompts.make_cot_output_prompt((code, "1"))
        cot_in = prompts.make_cot_input_prompt((code, "2"))
        assert direct_out.endswith("[PYTHON]\ndef f(x):\n    return x + 1\nassert f(1) == ??\n[/PYTHON]\n[ANSWER]\n")
        assert direct_in.endswith("[PYTHON]\ndef f(x):\n    return x + 1\nassert f(??) == 2\n[/PYTHON]\n[ANSWER]\n")
        assert cot_out.endswith("[PYTHON]\ndef f(x):\n    return x + 1\nassert f(1) == ??\n[/PYTHON]\n[THOUGHT]\n")
        assert cot_in.endswith("[PYTHON]\ndef f(x):\n    return x + 1\nassert f(??) == 2\n[/PYTHON]\n[THOUGHT]\n")
        for text in (direct_out, direct_in, cot_out, cot_in):
            assert "[MONOLOGUE]" not in text
            assert "# [L5]" not in text
    finally:
        sys.modules.pop("prompts", None)
        if "prompts" in before_modules:
            sys.modules["prompts"] = before_modules["prompts"]


@pytest.mark.parametrize(
    ("generation", "mode", "expected"),
    [
        ("noise\nANSWER] assert f(3) == 4 [/ANSWER]", "output", "4"),
        ("[ANSWER] assert f(3) == 4 [/ANSWER]", "input", "f(3)"),
        ("[ANSWER] assert f(3) == 4", "output", "4"),
        ("[ANSWER] assert f(1) == 2\nANSWER] assert f(3) == 4 [/ANSWER]", "output", "4"),
        # Raw-style generations (prompt + monologue containing "==" before [ANSWER]):
        (
            make_output_prompt("def f(x):\n    return 'a' if x == 0 else 'b'", "0")
            + "Trace: x == 0 is True, so branch returns \"a\".\n"
            + '[ANSWER]\nassert f(0) == "a"\n[/ANSWER]',
            "output",
            "'a'",
        ),
        # Raw-style generation where vLLM stripped stop="[/ANSWER]":
        (
            make_output_prompt("def f(x):\n    return ['x', 'y'] if x == 1 else []", "1")
            + "Check condition x == 1 -> True.\n"
            + '[ANSWER]\nassert f(1) == ["x", "y"]\n',
            "output",
            "['x', 'y']",
        ),
        # Raw-style input generation with "==" in monologue and quote back-conversion:
        (
            make_input_prompt("def f(s):\n    return s == 'ok'", "True")
            + "We need s == \"ok\" to be True.\n"
            + '[ANSWER]\nassert f("ok") == True\n[/ANSWER]',
            "input",
            "f('ok')",
        ),
        # Raw-style generation using the \nANSWER] fallback (dropped '[') and partial [/ANS:
        (
            make_output_prompt("def f(x):\n    return x == 2", "2")
            + "Evaluating x == 2 yields True.\n"
            + 'ANSWER]\nassert f(2) == "yes"\n[/ANS',
            "output",
            "'yes'",
        ),
        # rfind of [/ANS when an earlier [/ANS appears before the closing tag:
        (
            make_input_prompt("def f(s):\n    return s", "'[/ANS]'")
            + "Since input == output, try \"[/ANS]\".\n"
            + '[ANSWER]\nassert f("[/ANS]") == "[/ANS]" [/ANS',
            "input",
            "f('[/ANS]')",
        ),
        # Double- to single-quote back-conversion in both modes:
        ('[ANSWER] assert f("hi", "there") == ["ok"] [/ANSWER]', "input", "f('hi', 'there')"),
        ('[ANSWER] assert f("hi") == {"k": "v"} [/ANSWER]', "output", "{'k': 'v'}"),
    ],
)
def test_semcoder_extraction(generation, mode, expected):
    # The authors' extractor is the reference; `expected` documents the intent of each case.
    assert extract(generation, mode) == _upstream_process(generation, mode[0])


def test_cruxeval_sh_syntax_and_stubbed_runs(tmp_path):
    subprocess.run(["bash", "-n", str(CRUXEVAL_SH)], check=True)

    # Mirror the code-bench layout in tmp_path so cruxeval.sh runs unmodified without touching repo runs/.
    bench_llm = tmp_path / "benchmarks/llm"
    bench_llm.mkdir(parents=True)
    shutil.copy2(CRUXEVAL_SH, bench_llm / "cruxeval.sh")
    shutil.copy2(CRUXEVAL_SEMCODER_PY, bench_llm / "cruxeval_semcoder.py")
    (tmp_path / "third_party/cruxeval/inference").mkdir(parents=True)

    args_log = tmp_path / "args.json"
    raw_generation = (
        make_output_prompt("def f(x):\n    return 'yes' if x == 0 else 'no'", "0")
        + "At L5, x == 0 is True so f returns \"yes\".\n"
        + '[ANSWER]\nassert f(0) == "yes"\n[/ANSWER]'
    )
    # Upstream postprocess_generation with cot=False splits at the first "==" in the monologue.
    truncated_generation = "0 is True so f returns \"yes\".\n[ANSWER]\nassert f(0)"

    stub_main = bench_llm / "cruxeval_main.py"
    stub_main.write_text(
        "import json, os, sys\n"
        "from pathlib import Path\n"
        f"Path({str(args_log)!r}).write_text(json.dumps({{'argv': sys.argv[1:], 'MONOLOGUE': os.environ.get('MONOLOGUE')}}))\n"
        "save_path = Path(sys.argv[sys.argv.index('--save_generations_path') + 1])\n"
        f"save_path.write_text(json.dumps({{'0': [{truncated_generation!r}]}}))\n"
        "raw_path = Path(str(save_path).split('.json')[0] + '_raw.json')\n"
        f"raw_path.write_text(json.dumps({{'0': [{raw_generation!r}]}}))\n"
    )

    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    fake_conda = fake_bin / "conda"
    fake_conda.write_text(f"#!/usr/bin/env bash\necho {sys.executable}\n")
    fake_conda.chmod(fake_conda.stat().st_mode | stat.S_IXUSR)

    base_env = {**os.environ, "PATH": f"{fake_bin}:{os.environ['PATH']}"}

    def run_cruxeval(name, extra_env):
        env = {**base_env, "LIMIT": "1", "TASKS": "output_prediction", **extra_env}
        res = subprocess.run(
            ["bash", str(bench_llm / "cruxeval.sh"), "org/test-model", name],
            env=env,
            capture_output=True,
            text=True,
        )
        assert res.returncode == 0, f"stderr={res.stderr}\nstdout={res.stdout}"
        return json.loads(args_log.read_text())

    # COT=1, MONOLOGUE=0: must not execute "cot_" as a command, must pass --cot and 2048.
    cot_call = run_cruxeval("cot_model", {"COT": "1", "MONOLOGUE": "0"})
    cot_run = tmp_path / "runs/llm/cruxeval/cot_model/cot_temp0.2_output"
    assert (cot_run / "generations.json").exists()
    assert "--cot" in cot_call["argv"]
    assert cot_call["argv"][cot_call["argv"].index("--max_length_generation") + 1] == "2048"
    assert json.loads((cot_run / "generations.json").read_text()) == {"sample_0": [truncated_generation]}

    # MONOLOGUE=1: must extract from shard_0_raw.json (not truncated shard_0.json), omit --cot, default max_len 4096.
    mono_call = run_cruxeval("mono_model", {"MONOLOGUE": "1", "COT": "0"})
    mono_run = tmp_path / "runs/llm/cruxeval/mono_model/monologue_temp0.2_output"
    assert "--cot" not in mono_call["argv"]
    assert mono_call["argv"][mono_call["argv"].index("--max_length_generation") + 1] == "4096"
    assert json.loads((mono_run / "generations.json").read_text()) == {"sample_0": ["'yes'"]}

    # Default (COT=0, MONOLOGUE=0): empty prefix, no --cot, max_len 1024.
    default_call = run_cruxeval("base_model", {"COT": "0", "MONOLOGUE": "0"})
    default_run = tmp_path / "runs/llm/cruxeval/base_model/temp0.2_output"
    assert (default_run / "generations.json").exists()
    assert "--cot" not in default_call["argv"]
    assert default_call["argv"][default_call["argv"].index("--max_length_generation") + 1] == "1024"


def _copy_pinned_lcb_files(dest: Path) -> None:
    rel_files = (
        "lcb_runner/lm_styles.py",
        "lcb_runner/prompts/code_execution.py",
        "lcb_runner/prompts/code_generation.py",
        "lcb_runner/prompts/few_shot_examples/generation/func.json",
        "lcb_runner/prompts/few_shot_examples/generation/stdin.json",
    )
    use_git_head = (LCB_SUBMODULE / ".git").exists()
    for rel in rel_files:
        target = dest / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        if use_git_head:
            data = subprocess.check_output(["git", "-C", str(LCB_SUBMODULE), "show", f"HEAD:{rel}"])
        else:
            data = (LCB_SUBMODULE / rel).read_bytes()
        target.write_bytes(data)


@contextmanager
def _import_lcb_from(lcb_root: Path):
    saved_modules = {k: v for k, v in sys.modules.items() if k == "lcb_runner" or k.startswith("lcb_runner.")}
    for k in list(saved_modules):
        sys.modules.pop(k, None)

    with pytest.MonkeyPatch.context() as mp:
        mp.chdir(lcb_root)
        mp.syspath_prepend(str(lcb_root))
        lcb_pkg = types.ModuleType("lcb_runner")
        lcb_pkg.__path__ = [str(lcb_root / "lcb_runner")]
        mp.setitem(sys.modules, "lcb_runner", lcb_pkg)

        benchmarks = types.ModuleType("lcb_runner.benchmarks")
        benchmarks.__path__ = []
        benchmarks.CodeExecutionProblem = type("CodeExecutionProblem", (), {})
        mp.setitem(sys.modules, "lcb_runner.benchmarks", benchmarks)

        benchmarks_codegen = types.ModuleType("lcb_runner.benchmarks.code_generation")
        benchmarks_codegen.CodeGenerationProblem = type("CodeGenerationProblem", (), {})
        mp.setitem(sys.modules, "lcb_runner.benchmarks.code_generation", benchmarks_codegen)

        prompts = types.ModuleType("lcb_runner.prompts")
        prompts.__path__ = [str(lcb_root / "lcb_runner/prompts")]
        mp.setitem(sys.modules, "lcb_runner.prompts", prompts)

        try:
            lm_styles = importlib.import_module("lcb_runner.lm_styles")
            code_generation = importlib.import_module("lcb_runner.prompts.code_generation")
            code_execution = importlib.import_module("lcb_runner.prompts.code_execution")
            yield lm_styles, code_execution, code_generation
        finally:
            for k in list(sys.modules):
                if k == "lcb_runner" or k.startswith("lcb_runner."):
                    sys.modules.pop(k, None)
            sys.modules.update(saved_modules)


def test_lcb_patch_and_dispatch_on_clean_copy(tmp_path):
    if not (LCB_SUBMODULE / "lcb_runner/lm_styles.py").exists():
        pytest.skip("LiveCodeBench submodule is not checked out")

    question = type("Question", (), {"code": "def f(x):\n    return x", "input": "f(2)"})()

    # 1. Capture pre-patch default-style behavior from the pinned LiveCodeBench files.
    unpatched = tmp_path / "lcb_unpatched"
    _copy_pinned_lcb_files(unpatched)
    with _import_lcb_from(unpatched) as (orig_lm_styles, orig_code_execution, _):
        orig_deepseek_direct = orig_code_execution.format_prompt_execution(
            question, orig_lm_styles.LMStyle.DeepSeekCodeInstruct
        )
        orig_deepseek_cot = orig_code_execution.format_prompt_execution_cot(
            question, orig_lm_styles.LMStyle.DeepSeekCodeInstruct
        )

    # 2. Copy pinned files to tmp_path and apply the patch cleanly.
    patched = tmp_path / "lcb_patched"
    _copy_pinned_lcb_files(patched)
    subprocess.run(["git", "init", "-q"], cwd=patched, check=True)
    subprocess.run(["git", "apply", str(LCB_PATCH)], cwd=patched, check=True)

    with _import_lcb_from(patched) as (lm_styles, code_execution, code_generation):
        LMStyle = lm_styles.LMStyle
        LanguageModelStore = lm_styles.LanguageModelStore
        PromptConstants = code_generation.PromptConstants

        # Both SemCoder checkpoints are registered with LMStyle.SemCoder.
        assert "semcoder/semcoder_1030" in LanguageModelStore
        assert "semcoder/semcoder_s_1030" in LanguageModelStore
        assert LanguageModelStore["semcoder/semcoder_1030"].model_style == LMStyle.SemCoder
        assert LanguageModelStore["semcoder/semcoder_s_1030"].model_style == LMStyle.SemCoder

        # Line labels match the verbatim upstream snippet across edge cases (no quote rewriting in LCB).
        for code in ANNOTATION_CASES:
            expected_prompt = (
                "Simulate the Execution: You are given a Python function and an assertion containing a function input. "
                "Complete the assertion containing the execution output corresponding to the given input in [ANSWER] "
                "and [/ANSWER] tags.\n[PYTHON]\n"
                f"{_upstream_annotate(code)}\nassert f(f('x')) == ??\n[/PYTHON]\n[MONOLOGUE]\n"
            )
            assert code_execution.make_semcoder_output_prompt((code, "f('x')")) == expected_prompt

        # SemCoder monologue dispatch keeps the verbatim assert f({input}) == ?? quirk.
        assert code_execution.make_semcoder_output_prompt((question.code, question.input)).endswith(
            "[PYTHON]\ndef f(x): # [L5]\n    return x # [L6]\n"
            "assert f(f(2)) == ??\n[/PYTHON]\n[MONOLOGUE]\n"
        )
        assert code_execution.format_prompt_execution_cot(
            question, LMStyle.SemCoder
        ) == code_execution.make_semcoder_output_prompt((question.code, question.input))

        # GenericBase returns the raw prompt unchanged (direct and CoT).
        direct_prompt = code_execution.make_direct_output_prompt((question.code, question.input))
        cot_prompt = code_execution.make_cot_output_prompt((question.code, question.input))
        assert code_execution.format_prompt_execution(question, LMStyle.GenericBase) == direct_prompt
        assert code_execution.format_prompt_execution_cot(question, LMStyle.GenericBase) == cot_prompt

        # CodeQwenInstruct uses the REAL SYSTEM_MESSAGE_CODEQWEN and closes the user turn / opens assistant turn.
        assert PromptConstants.SYSTEM_MESSAGE_CODEQWEN == (
            "<|im_start|>system\nYou are a helpful assistant.<|im_end|>\n<|im_start|>user"
        )
        assert code_execution.format_prompt_execution(question, LMStyle.CodeQwenInstruct) == (
            f"{PromptConstants.SYSTEM_MESSAGE_CODEQWEN}\n\n{direct_prompt}<|im_end|>\n<|im_start|>assistant\n"
        )
        assert code_execution.format_prompt_execution_cot(question, LMStyle.CodeQwenInstruct) == (
            f"{PromptConstants.SYSTEM_MESSAGE_CODEQWEN}\n\n{cot_prompt}<|im_end|>\n<|im_start|>assistant\n"
        )

        # Default style (DeepSeekCodeInstruct) is completely unchanged by the patch.
        assert (
            code_execution.format_prompt_execution(question, LMStyle.DeepSeekCodeInstruct) == orig_deepseek_direct
        )
        assert (
            code_execution.format_prompt_execution_cot(question, LMStyle.DeepSeekCodeInstruct) == orig_deepseek_cot
        )
        assert direct_prompt.endswith(
            "[PYTHON]\ndef f(x):\n    return x\nassert f(2) == ??\n[/PYTHON]\n[ANSWER]\n"
        )

    # Confirm sys.modules and sys.path have no leftover lcb_runner imports or tmp_path entries.
    assert not any(k == "lcb_runner" or k.startswith("lcb_runner.") for k in sys.modules)
    assert str(patched) not in sys.path
    assert str(unpatched) not in sys.path


# Verbatim from ARiSE-Lab/SemCoder@edc4ad39 experiments/cruxeval_prompts.py and process_cruxeval.py (reference only).
def _upstream_output_prompt(s):
    special_token = "[MONOLOGUE]"
    code, input = s
    code = code.split("\n")
    for i, line in enumerate(code, 1):
        if line.strip() != "":
            code[i-1] = f"{line} # [L{i + 4}]"
    code = "\n".join(code)
    return f"""Simulate the Execution: You are given a Python function and an assertion containing a function input. Complete the assertion containing the execution output corresponding to the given input in [ANSWER] and [/ANSWER] tags.
[PYTHON]
{code}
assert f({input}) == ??
[/PYTHON]
{special_token}
"""


def _upstream_input_prompt(s):
    special_token = "[MONOLOGUE]"
    code, output = s
    return f"""Deduce the Semantic Constraints: You are given a Python program and its expected output. Find one input such that executing the program with the input leads to the given output. Complete the assertion with one such input in between [ANSWER] and [/ANSWER].
PYTHON]
{code}
assert f(??) == {output}
[/PYTHON]

{special_token}
"""


def _upstream_process(raw, task):
    if "\nANSWER]" in raw:
        start = raw.rfind("ANSWER]") + len("ANSWER]")
    else:
        start = raw.rfind("[ANSWER]") + len("[ANSWER]")
    end = raw.rfind("[/ANS")
    if start == -1:
        start = 0
    if end == -1 or end < start:
        end = len(raw)
    answer = raw[start:end]
    if task == 'o':
        if "==" in answer:
            answer = answer.split("==")[1].strip()
        if "assert" in answer:
            answer = answer.split("assert")[1].strip()
    elif task == 'i':
        if "==" in answer:
            answer = answer.split("==")[0].strip()
        if "assert" in answer:
            answer = answer.split("assert")[1].strip()
    answer = answer.replace('"', "'")
    return answer


CODES = ["def f(x):\n    return x + 1", "def f(s):\n\n    s = s.upper()\n    return s\n", "def f(a, b):\n    if a == b:\n        return 'eq'\n    return \"ne\"\n\n"]


def test_prompts_match_upstream_byte_for_byte():
    semcoder = _load_cruxeval_semcoder()

    for code in CODES:
        norm = code.replace("'", '"')
        assert semcoder.make_output_prompt(code, "'ab', 2") == _upstream_output_prompt((norm, '"ab", 2'))
        assert semcoder.make_input_prompt(code, "'AB'") == _upstream_input_prompt((norm, '"AB"'))


def test_extract_matches_upstream_on_edge_cases():
    semcoder = _load_cruxeval_semcoder()

    prompt = _upstream_output_prompt((CODES[2], "1, 1"))
    tails = [
        "x == y holds, so we return.\n[ANSWER]\nassert f(1, 1) == \"eq\"\n",
        "Now if a == b at [L6]...\n[ANSWER]\nassert f(1, 1) == 'eq'",
        "no answer tags at all, a == b",
        "dropped bracket:\nANSWER]\nassert f(1, 1) == \"eq\"\n[/ANSWER]",
        "\nANSWER] early\n[ANSWER]\nassert f(2) == 3 assert again",
        "",
    ]
    for tail in tails:
        for raw in (prompt + tail, tail):
            assert semcoder.extract(raw, "output") == _upstream_process(raw, "o")
            assert semcoder.extract(raw, "input") == _upstream_process(raw, "i")
