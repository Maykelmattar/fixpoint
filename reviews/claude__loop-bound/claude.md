Reviewed: 660c050

Independent Claude reviewer (a fresh subagent): APPROVE, no blocking findings.
- Read about 60 dropped answers against their sources across the k = 1, 2, 3, 4, 6, 7, 10 and square-root windows:
  all int-range artefacts but one (`rep(214748364) n--;`, p03696/s199831900, a real constant behind a macro).
- Reproduced every number, and checked that no frozen or registered artefact changes. The eval sets have no such
  answer, no preregistration uses `data/p2/tasks` or `loop_bound`, E2's encoder data is unaffected, and
  test_eval_v2 passes. Mutation-tested the new test.

Applied after review (the recommended fix and the nits):
- The window's upper edge is now 2^31 / k + 1, which also catches `<=` loops and non-integer INT_MAX / k (1073741824
  ×66 was the most common kept bound over 10⁶). The square-root window is widened to 46343 and gets the step-2
  window 23165–23171. Tests cover the new edges.
- Numbers are recomputed: 3,355 dropped (15.5%), 18,319 remaining in 11,394 programs, and the table.
- The doc now gives the window widths per k, notes the one wrong drop, describes the artefacts that remain (short
  counters, larger divisors, macro loops) at about 1–2%, and gives train.jsonl's four such answers.
- Not changed: the reviewer noted that the older `no_bound` rule (answer >= INT_MAX) also drops a few real bounds
  above INT_MAX, such as 10^10 with long long counters. That rule predates this PR.
