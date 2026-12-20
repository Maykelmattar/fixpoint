Reviewed: 7dec8179618c78d515ea5386c7391b9fdf975def
# Claude review: gemini/gpu-kit (risk high)
VERDICT: APPROVE

Read send.sh, run.sh, fetch.sh, summary.py, docs/gpu.md and the tests. Fixed before this commit:
- send.sh would have shipped .git/worktrees (2.0 GB of agent worktree metadata) and prime-rl's module objects; both are now excluded and the test checks it.
- send.sh refused whenever a submodule had local content changes, which is always the case once setup_envs.sh has applied the LiveCodeBench patch; it now ignores dirty submodule contents (--ignore-submodules=dirty) but still refuses on changed submodule pointers.
- fetch.sh only pulled runs/; the LLM wrappers write generations under code-bench/runs/, which is now fetched too, without weights (tested).
- Spec status updates left uncommitted on main by earlier finishes are committed here so the main checkout is clean for send.sh.
Checked: CRUXEval scored_results pass_at_1 and LiveCodeBench code-execution pass@1 are both on a 0-100 scale upstream (evaluate_generations.py:36, compute_code_execution_metrics.py:47), matching summary.py. The m1 workers partition indices exactly (i % N), failures do not stop the rest, and reruns skip finished runs through m1_encoders.py.
Not executed on a GPU.
