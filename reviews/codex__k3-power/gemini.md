Reviewed: f9ba82a8c01ab2c9b9b4d87a30bee1b58ca55251
VERDICT: APPROVE

No blocker or major findings. Fairness, leakage, soundness/scoring, benchmark faithfulness, and statistical formulas (noncentral $t$ MDE at $df \in \{4, 8\}$, binomial accuracy SE, and multinomial delta-method F1 SE) all check out.

### Findings

- **minor** `tests/test_power.py:33-40`: `test_seed_42_inputs` asserts that the checked-in `configs/power_inputs.yaml` contains only seed 42 matching `docs/reproductions.yaml` and prints six `"1 seed"` rows, while `scripts/power/collect.py:49` and `scripts/power/run_seeds.sh:3` instruct overwriting `configs/power_inputs.yaml` in place after the 3-seed sweep.
  - **Failure scenario**: Once the human runs `run_seeds.sh` and `uv run python scripts/power/collect.py`, `configs/power_inputs.yaml` will hold seeds `42, 43, 44`, causing `uv run pytest -q` to fail in `test_seed_42_inputs` even though the documented workflow was followed.
  - **Suggested fix**: Test the `"1 seed"` rendering path on a temporary YAML fixture in `tmp_path` (matching `test_collect_round_trip`), and keep the checked-in `configs/power_inputs.yaml` test limited to schema/invariant checks (or plan to update `test_seed_42_inputs` in the post-sweep PR that writes `docs/power.md`).

- **minor** `scripts/power/power_analysis.py:38-39`: `sampling_floor` hardcodes ReVeal's `1/11` positive rate (`2 * n_test / 11`) whenever `metric == "F1"`.
  - **Failure scenario**: If a future F1 benchmark with a different class balance (such as PrimeVul at ~3% positive rate) is added to `configs/power_inputs.yaml`, `sampling_floor` will silently understate its F1 standard error.
  - **Suggested fix**: Acceptable for K3 since the docstring, table footer, and `docs/decisions/2026-12-19-k3-power.md` all document the ReVeal 1:10 assumption; if additional F1 benchmarks are added later, accept an optional per-row positive prevalence in the input YAML.
