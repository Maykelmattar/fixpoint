"""The LLM pilot's data and reward (scripts/llm/grpo_pilot.py); training itself needs TRL and is smoke-run apart."""

import argparse
import importlib.util
import json
from collections import Counter
from pathlib import Path

import pytest

from fixpoint.scoring import gold_reply
from fixpoint.tasks import shuffled_answers

spec = importlib.util.spec_from_file_location("grpo_pilot", Path(__file__).resolve().parents[1] / "scripts/llm/grpo_pilot.py")
pilot = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pilot)
FIELDS, arm_rows, reward, sample = pilot.FIELDS, pilot.arm_rows, pilot.reward, pilot.sample

ROWS = [
    {"id": "a:value_range:0", "family": "value_range", "format": "range", "answer": [0, 9], "prompt": "p0"},
    {"id": "a:value_range:1", "family": "value_range", "format": "range", "answer": [-1, 1], "prompt": "p1"},
    {"id": "a:runtime_error:0", "family": "runtime_error", "format": "yes_no", "answer": True, "prompt": "p2"},
    {"id": "a:runtime_error:1", "family": "runtime_error", "format": "yes_no", "answer": False, "prompt": "p3"},
    {"id": "a:loop_bound:0", "family": "loop_bound", "format": "count", "answer": 10, "prompt": "p4"},
    {"id": "a:pointer_targets:0", "family": "pointer_targets", "format": "names", "answer": ["x"], "prompt": "p5"},
    {"id": "a:branch:0", "family": "branch", "format": "pair", "answer": [True, False], "prompt": "p6"},
]


def completion(text):
    return [{"role": "assistant", "content": text}]


def test_reward_scores_each_format_against_its_row():
    gold = [completion(gold_reply(r)) for r in ROWS]
    formats, answers = [r["format"] for r in ROWS], [json.dumps(r["answer"]) for r in ROWS]
    assert reward(gold, formats, answers) == [1.0] * len(ROWS)
    shifted = gold[1:] + gold[:1]  # every reply now answers another row's question
    assert all(s < 1.0 for s in reward(shifted, formats, answers))
    assert reward([completion("no tags")] * len(ROWS), formats, answers) == [0.0] * len(ROWS)
    with pytest.raises(ValueError):
        reward(gold[:2], formats, answers)


def write(path, rows):
    path.write_text("".join(json.dumps(dict(r, extra=1)) + "\n" for r in rows))


def test_sample_is_seeded_complete_and_trimmed(tmp_path):
    (tmp_path / "d").mkdir()
    write(tmp_path / "d" / "tasks-00000.jsonl", ROWS[:4])
    write(tmp_path / "d" / "tasks-00001.jsonl", ROWS[4:])
    files = sorted((tmp_path / "d").glob("tasks-*.jsonl"))
    first = sample(files, 5, 42)
    assert first == sample(files, 5, 42) and len(first) == 5
    assert len({r["id"] for r in first}) == 5 and {r["id"] for r in first} <= {r["id"] for r in ROWS}
    assert all(set(r) == set(FIELDS) for r in first)
    assert sorted(r["id"] for r in sample(files, 7, 1)) == sorted(r["id"] for r in ROWS)
    with pytest.raises(SystemExit):
        sample(files, 8, 42)


def test_shuffled_answers_keep_order_ids_and_family_marginals():
    rows = ROWS * 3
    control = shuffled_answers(rows, 42)
    assert control == shuffled_answers(rows, 42)
    assert [r["id"] for r in control] == [r["id"] for r in rows]
    assert [r["prompt"] for r in control] == [r["prompt"] for r in rows]
    for family in {r["family"] for r in rows}:
        def answers(rs, f=family):
            return Counter(json.dumps(r["answer"]) for r in rs if r["family"] == f)
        assert answers(control) == answers(rows)
    assert all(c["format"] == r["format"] for c, r in zip(control, rows, strict=True))
    assert [r["answer"] for r in control] != [r["answer"] for r in rows]


def test_arm_rows_use_each_prompt_once(tmp_path):
    path = tmp_path / "train.jsonl"
    write(path, ROWS[:4])
    args = argparse.Namespace(train=path, group=4, steps=2, rollouts=8, arm="shuffled", seed=42)
    rows = arm_rows(args)
    assert [r["id"] for r in rows] == [r["id"] for r in ROWS[:4]]
    assert rows == shuffled_answers(arm_rows(argparse.Namespace(**{**vars(args), "arm": "fixpoint"})), 42)
    with pytest.raises(SystemExit):
        arm_rows(argparse.Namespace(**{**vars(args), "steps": 3}))
