---
id: m1-repro-collector
title: "Collect 3-seed reproduction scores into docs/reproductions.yaml"
milestone: M1
plan_sections: ["Phase 1: Reproducing the state of the art"]
experiments: []
agent: gemini
risk: low
status: in_progress
blocked_reason: ""
created: 2026-12-19
done: null
---
# Goal
scripts/power/collect.py turns runs/power/*/result.json into configs/power_inputs.yaml. Phase 1 needs the same seeds in
docs/reproductions.yaml, which feeds the dashboard's reproduction drift (tolerance: max of 1.0 point or 2 standard deviations).

# Work
Add a `--reproductions PATH` option to scripts/power/collect.py. With it, also update PATH (default unchanged when the
flag is absent): for each collected target, replace its `seeds` mapping with the collected seeds (rounded to one decimal,
as the harness scores are), and keep every other key (`explanation`, `used_in_results`) and every other entry as is.
Add a target that does not exist yet with `explanation: null, used_in_results: false`. Keep file order stable.
Never write historical seed-42 values in as extra seeds: only collected results count.

# Acceptance
Tests in tests/test_power.py, using tmp_path only:
- existing target: seeds replaced, explanation and used_in_results kept, other entries untouched;
- new target appended with the defaults;
- without the flag, docs/reproductions.yaml is not touched.
`uv run ruff check .` and `uv run pytest -q` pass.
