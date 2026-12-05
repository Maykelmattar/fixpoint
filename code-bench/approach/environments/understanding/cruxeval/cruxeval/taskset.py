"""CRUXEval output (CRUXEval-O) and input (CRUXEval-I) prediction.

Prompts are upstream's verbatim (`prompts.py`); answer extraction mirrors upstream's
`postprocess_generation` and scoring its `evaluate_score`: the extracted answer is
spliced into `assert <output> == <answer>` after the function and executed.
"""

import json
from collections.abc import Iterator
from pathlib import Path
from typing import Literal

import verifiers.v1 as vf

from cruxeval import prompts

DATASET_NAME = "cruxeval-org/cruxeval"
# Upstream: check_correctness(code_to_execute, 3).
TIMEOUT = 3.0
VERIFY = (Path(__file__).parent / "verify.py").read_bytes()


def extract_answer(reply: str, mode: str) -> str:
    """Upstream postprocess_generation, applied to a chat reply instead of a prompt continuation.

    Upstream generation stops at `[/ANSWER]`; the direct prompts end in `[ANSWER]`,
    the CoT ones make the model write it, so both reduce to "text after [ANSWER]".
    """
    generation = reply.split("[/ANSWER]")[0]
    if "[ANSWER]" in generation:
        generation = generation.split("[ANSWER]")[1].strip()
    if mode == "output":
        if "==" in generation:
            generation = generation.split("==")[1].strip()
    else:
        if "==" in generation:
            generation = generation.split("==")[0].strip()
        if "assert f" in generation:
            generation = "f" + generation.split("assert f")[1].strip()
    return generation.strip()


class CruxEvalData(vf.TaskData):
    mode: Literal["output", "input"]
    code: str
    input: str
    output: str


class CruxEvalTask(vf.Task[CruxEvalData]):
    async def check(self, answer: str, trace_id: str, runtime: vf.Runtime) -> bool:
        data = self.data
        # Upstream evaluate_score rejects these before executing anything.
        if data.mode == "input" and "f(" not in answer:
            return False
        if data.mode == "output" and f"f({data.input})" in answer:
            return False
        payload_path = f"/tmp/cruxeval/{trace_id}.json"
        program = f"{data.code}\nassert {data.output} == {answer}"
        await runtime.write(payload_path, json.dumps({"program": program}).encode())
        result = await runtime.run_uv_script(VERIFY, args=[payload_path, str(TIMEOUT)])
        if result.exit_code != 0:
            raise RuntimeError(f"verify.py failed: {result.stderr.strip()[-1000:]}")
        return json.loads(result.stdout.strip().splitlines()[-1])["passed"]

    @vf.reward(weight=1.0)
    async def passed(self, trace: vf.Trace, runtime: vf.Runtime) -> float:
        answer = extract_answer(trace.last_reply or "", self.data.mode)
        trace.info["answer"] = answer
        return float(await self.check(answer, trace.id, runtime))

    @vf.metric
    async def answer_tags(self, trace: vf.Trace) -> float:
        """Whether the reply closed an [ANSWER] block (format diagnostics, not scored upstream)."""
        return float("[/ANSWER]" in (trace.last_reply or ""))

    async def validate(self, runtime: vf.Runtime) -> bool:
        gold = self.data.output if self.data.mode == "output" else f"f({self.data.input})"
        return await self.check(gold, f"validate-{self.data.id}", runtime)


class CruxEvalConfig(vf.TasksetConfig):
    mode: Literal["output", "input"] = "output"
    cot: bool = False


class CruxEvalTaskset(vf.Taskset[CruxEvalTask, CruxEvalConfig]):
    def load(self) -> Iterator[CruxEvalTask]:
        from datasets import load_dataset

        mode, cot = self.config.mode, self.config.cot
        if mode == "output":
            make_prompt = prompts.make_cot_output_prompt if cot else prompts.make_direct_output_prompt
        else:
            make_prompt = prompts.make_cot_input_prompt if cot else prompts.make_direct_input_prompt
        for row in load_dataset(DATASET_NAME, split="test"):
            given = row["input"] if mode == "output" else row["output"]
            yield CruxEvalTask(
                CruxEvalData(
                    id=row["id"],
                    name=row["id"],
                    prompt=make_prompt((row["code"], given)),
                    mode=mode,
                    code=row["code"],
                    input=row["input"],
                    output=row["output"],
                ),
                config=self.config.task,
            )


__all__ = ["CruxEvalTask", "CruxEvalTaskset"]
