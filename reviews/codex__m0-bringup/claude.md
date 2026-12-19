Reviewed: 0ac9cd9cc9e0ca41aaecf6bcadb25374af4f0181
# Claude review: codex/m0-bringup (risk high)
VERDICT: APPROVE

Checked outside the sandbox: 235 tests pass, every cluster script passes bash -n, and check_group passes for K4-encoder and K4-llm.

- Encoder arms are matched: same seed, data, order, steps (64 x 4 = one pass over 256 examples), and identical forward/backward work. The MLM arm keeps the head with weight 0, so its RNG use (head init, masking) is identical. The reachability input is the code alone; the question and answer never enter it.
- LLM arms differ only in the tasks file (and run name). The shuffled control permutes answers within each family, keeping prompts, order and answer frequencies. prime-rl (pinned a566e5d8e) evaluates v0 by default (EvalSource.first_trigger), and interval 10 gives v10, matching the pre-registration.
- Leakage guards: prepare_k4 refuses held-out targets from tasks/eval.jsonl, requires a non-empty committed decontamination log, and checks the corpus can feed both pilots before freezing inputs.
- Gemini round-2 minors: the unixcoder snapshot was added to the cache list and srun got CPU and memory requests. Not done: a summary.json sibling check. fixpoint tasks already handles a missing summary, so this stays a note.
- Known gap, documented: no PrimeVul runner yet, so the encoder pilot's PrimeVul half needs one before it runs.
- The pre-registrations need the human's approval in the PR. I did not add the human-approved label.
