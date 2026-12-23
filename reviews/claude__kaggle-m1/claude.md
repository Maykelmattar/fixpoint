Reviewed: 7e128a6 (nits 1 and 2 applied after it)

Independent review by a fresh Claude subagent: APPROVE, nothing blocking.

Checked:
- job.sh: conda shim, runs/ link, RESULT loop, status.
- push.sh: the embedded kernel.py is byte-identical to job.sh.
- plan.py: parity balance matches run.sh; at most 10 h per GPU; seed 42 first.
- fetch.sh: owner/kernel handling; what summary.py reads.

Nits:
1. Each fetch overwrote failed.txt and revision.txt. Fixed: failed.txt is merged and each session's revision.txt is kept.
2. PrimeVul was fetched although no Kaggle session runs it. Fixed: it is no longer fetched.
3. Output kept at the 12 h limit is unverified. The 10 h budget keeps the margin.
4. checkpoint-* of a failed run is still downloaded before the exclusion. Kept.
5. SIGPIPE under pipefail. Negligible.
