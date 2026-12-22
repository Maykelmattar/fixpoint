Reviewed: 5a9c38186ce142278318c498b43eaac30e4eec38

Verdict: approve. Independent review by a fresh Claude agent, two rounds.
Round 1 (8a9fa07): output identical to `fixpoint tasks --balance 0.6` on the pilot, deterministic, ids unique,
memory fits (~4.2M light records, ~3 GB). Blocking: programs where Eva cuts every path at an *unknown* alarm
(out-of-bounds only on the last iteration) passed the filters; 13 of 16 balanced reachability=false tasks were
refuted by E1. Minor: reachability answered from the first CIL statement of a line; duplicate prompts with
conflicting answers; narrow invalid-status check; majority shares missing for non-yes/no families; eva_args
provenance; absolute file paths; stale .work.
Round 2 (5a9c381): no blocking issues. Nonterm, invalid-status and E1-flag filters; clean() fixes the two
tasks.py quirks without touching tasks.py (it produced the frozen tasks/eval.jsonl). Matches
generate+clean+balance exactly, byte-identical across --jobs, no conflicting or duplicate prompts, no absolute
paths, no kept program refuted by E1; 27 certain reachability/branch answers spot-checked as correct.
Caveat: E1 covers only programs with executed sample inputs; elsewhere the nonterm and invalid filters protect
the data (they caught every path-cutting program in the pilot).
