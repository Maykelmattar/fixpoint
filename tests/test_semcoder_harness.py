import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT / "code-bench/benchmarks/llm"))
from cruxeval_semcoder import extract, make_input_prompt, make_output_prompt  # noqa: E402


def test_cruxeval_semcoder_prompt_verbatim_quirks():
    code = "def f(x):\n    return x + 1"
    assert make_input_prompt(code, "2") == (
        "Deduce the Semantic Constraints: You are given a Python program and its expected output. Find one input "
        "such that executing the program with the input leads to the given output. Complete the assertion with one "
        "such input in between [ANSWER] and [/ANSWER].\n\nPYTHON]\n"
        "def f(x):\n    return x + 1\nassert f(??) == 2\n[/PYTHON]\n\n[MONOLOGUE]\n"
    )
    assert make_output_prompt(code, "'hi'") == (
        "Simulate the Execution: You are given a Python function and an assertion containing a function input. "
        "Complete the assertion containing the execution output corresponding to the given input in [ANSWER] and "
        "[/ANSWER] tags.\n\n[PYTHON]\n"
        "def f(x):  # [L4]\n    return x + 1  # [L5]\n"
        'assert f("hi") == ??\n[/PYTHON]\n[MONOLOGUE]\n'
    )


@pytest.mark.parametrize(
    ("generation", "mode", "expected"),
    [
        ("noise\nANSWER] assert f(3) == 4 [/ANSWER]", "output", "4"),
        ("[ANSWER] assert f(3) == 4 [/ANSWER]", "input", "f(3)"),
        ("[ANSWER] assert f(3) == 4", "output", "4"),
        ("[ANSWER] assert f(1) == 2\nANSWER] assert f(3) == 4 [/ANSWER]", "output", "4"),
    ],
)
def test_semcoder_extraction(generation, mode, expected):
    assert extract(generation, mode) == expected


def test_lcb_dispatch_and_default_prompt():
    lcb = str(ROOT / "code-bench/third_party/LiveCodeBench")
    sys.path.insert(0, lcb)
    benchmarks = types.ModuleType("lcb_runner.benchmarks")
    benchmarks.__path__ = []
    benchmarks.CodeExecutionProblem = type("CodeExecutionProblem", (), {})
    sys.modules["lcb_runner.benchmarks"] = benchmarks
    prompts = types.ModuleType("lcb_runner.prompts")
    prompts.__path__ = [str(Path(lcb) / "lcb_runner/prompts")]
    sys.modules["lcb_runner.prompts"] = prompts
    code_generation = types.ModuleType("lcb_runner.prompts.code_generation")
    code_generation.PromptConstants = type(
        "PromptConstants", (), {"SYSTEM_MESSAGE_CODEQWEN": "QWEN SYSTEM"}
    )
    code_generation.format_prompt_generation = lambda *args: ""
    sys.modules["lcb_runner.prompts.code_generation"] = code_generation
    from lcb_runner.lm_styles import LMStyle
    from lcb_runner.prompts.code_execution import (
        format_prompt_execution,
        format_prompt_execution_cot,
        make_direct_output_prompt,
        make_semcoder_output_prompt,
    )

    question = type("Question", (), {"code": "def f(x):\n    return x", "input": "f(2)"})()
    assert make_semcoder_output_prompt((question.code, question.input)).endswith(
        "[PYTHON]\ndef f(x):  # [L4]\n    return x  # [L5]\n"
        "assert f(f(2)) == ??\n[/PYTHON]\n[MONOLOGUE]\n"
    )
    assert format_prompt_execution_cot(question, LMStyle.SemCoder) == make_semcoder_output_prompt(
        (question.code, question.input)
    )
    assert format_prompt_execution(question, LMStyle.GenericBase) == make_direct_output_prompt(
        (question.code, question.input)
    )
    qwen = format_prompt_execution(question, LMStyle.CodeQwenInstruct)
    assert qwen.startswith("QWEN SYSTEM\n\n")
    assert qwen.endswith(make_direct_output_prompt((question.code, question.input)))
    # Pin a known upstream default prompt byte-for-byte.
    assert make_direct_output_prompt((question.code, question.input)).endswith(
        "[PYTHON]\ndef f(x):\n    return x\nassert f(2) == ??\n[/PYTHON]\n[ANSWER]\n"
    )
