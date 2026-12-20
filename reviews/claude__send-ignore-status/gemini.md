Reviewed: f562fdd3a81f3218d536581816d28d32df54247f
VERDICT: APPROVE

No findings: the pathspec exclusion (`-- . ':!agent-tasks'`) in [send.sh](file:///tmp/tmp.buiQxpyHEW/scripts/gpu/send.sh#L19-L21) runs from the repo root, ignores only `agent-tasks/` bookkeeping while preserving the dirty-tree guard for all other tracked files, is covered by [test_gpu_kit.py](file:///tmp/tmp.buiQxpyHEW/tests/test_gpu_kit.py#L142-L155), and has no impact on fairness, data leakage, soundness, or benchmark harnesses.
