Reviewed: 69aa55d20b949a93f5858d5eb6c87a2831677f66
# Claude review: gemini/reval-harness (risk high)
VERDICT: APPROVE

- Published values checked against arXiv 2403.16437v3 Table III (CodeLlama-7B-Instruct, few-shot direct): CCP 55.6, PSP Acc 25.1, EPP 10.8, OP 62.6, IC 4.1. They match plan_index. The average 38.5 confirms that PSP Acc, not F1 (47.2), is the averaged state metric, as scored here.
- Settings match Section IV-D: temperature 0.8, max tokens 256 direct / 1024 CoT, five repeats reported as mean and standard deviation, vLLM defaults, unquantized.
- The wrapper uses the authors' VllmClientModel (completions API, stop [/ANSWER]) against a local vLLM server. Each repeat runs in its own directory, so the consistency task reads that repeat's generations. reval_score.py reads the final metrics line that evaluation.py appends (line 123) and the "Consistency score" print (line 702).
- Patch: model routing, empty-chunk guard, lazy bullet import and the NumPy 2 np.mat shim for ClassEval code. Applied idempotently by setup_envs.sh, submodule untouched.
- Minor, non-blocking: the four tasks run concurrently against one server, which does not change any per-request result.
Not executed on a GPU.
- CI fix by Claude: the test module imported NumPy at top level, which CI lacks; the NumPy test now uses importorskip.
