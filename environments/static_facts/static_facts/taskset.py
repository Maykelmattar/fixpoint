"""static-facts: questions about C code whose answers come from static analyzers.

Tasks are produced by `fixpoint tasks` (one JSON object per line) and scored with
fixpoint.scoring against the analyzer's answer; nothing is executed. Answer-only, so
it runs with the `null` harness on any runtime.
"""

import json
from collections.abc import Iterator
from pathlib import Path

import verifiers.v1 as vf

from fixpoint.scoring import final_answer, gold_reply, score, tagged_answer


class StaticFactsData(vf.TaskData):
    family: str
    format: str
    answer: list | bool | int
    certain: bool
    function: str
    line: int | None = None


class StaticFactsTask(vf.Task[StaticFactsData]):
    def as_task(self) -> dict:
        return {"format": self.data.format, "answer": self.data.answer}

    @vf.reward(weight=1.0)
    async def correct(self, trace: vf.Trace) -> float:
        reply = trace.last_reply or ""
        trace.info["answer"] = final_answer(reply)
        return score(self.as_task(), reply)

    @vf.metric
    async def answered(self, trace: vf.Trace) -> float:
        """Whether the reply had <answer></answer> tags (format diagnostics)."""
        return float(tagged_answer(trace.last_reply or "") is not None)

    async def validate(self, runtime: vf.Runtime) -> bool:
        return score(self.as_task(), gold_reply(self.as_task())) == 1.0


class StaticFactsConfig(vf.TasksetConfig):
    tasks_path: str = "tasks/tasks.jsonl"
    families: list[str] | None = None
    """Only these task families (default: all)."""
    certain_only: bool = False
    """Only tasks whose answer follows from the analyzers' soundness."""


class StaticFactsTaskset(vf.Taskset[StaticFactsTask, StaticFactsConfig]):
    def load(self) -> Iterator[StaticFactsTask]:
        for line in Path(self.config.tasks_path).read_text().splitlines():
            row = json.loads(line)
            if self.config.families and row["family"] not in self.config.families:
                continue
            if self.config.certain_only and not row["certain"]:
                continue
            yield StaticFactsTask(
                StaticFactsData(
                    id=row["id"],
                    name=row["id"],
                    prompt=row["prompt"],
                    family=row["family"],
                    format=row["format"],
                    answer=row["answer"],
                    certain=row["certain"],
                    function=row["function"],
                    line=row["line"],
                ),
                config=self.config.task,
            )


__all__ = ["StaticFactsTask", "StaticFactsTaskset"]
