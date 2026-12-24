Reviewed: 87c5bf9

Independent Claude reviewer (fresh subagent), two rounds; owner delegation of 2026-12-23, no `human-approved` label.

Round 1 (5071d0c): approve. Every value in docs/reproductions.yaml and configs/power_inputs.yaml matches its run's
score.json (34 runs, 20 targets, zero mismatches); re-running collect.py reproduces both files byte for byte; no
failed runs. Replacing the local seed-42 rows with Kaggle runs keeps every seed on the same hardware and harness.
Non-blocking: two-seed spread widened the drift band; provenance; a consistency test.

Round 2 (87c5bf9): approve. The band is max(1, 2 sd) only from three seeds (±1 below); each row has `source`; the
consistency test fails if the two files diverge. Optional 3-seed band test added afterwards.
