Reviewed: ff5eee9

Independent Claude reviewer (fresh subagent), one round; owner delegation of 2026-12-23, no `human-approved` label.

Verdict: approve.
- **Notebook:** the cells parse and ruff passes. The data downloads in both modes, and `PROBE_LENGTHS` is set before the job starts.
- **Job:** it reads the lengths as intended. Each synthetic word is one token. About 2,234 numbers is far below the
  environment-size limit.
- **Match with a real run:** real and synthetic programs both pad to `min(n + 4, 1024)` through the same truncation and
  collator. The sample skips TRACED's label filter: all kept rows average about 420 tokens per batch, the sample 409,
  so the probe is about 3% short (recorded in the task file).
- **Figures:** recomputed. Median 151, 1.8% cut, 409 tokens per batch with special tokens (the task file had 405 without
  them; corrected).

Non-blocking, noted: if the notebook prints "probe lengths in words", the probe understates the time. Check for that
line before pricing the runs.
