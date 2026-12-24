Reviewed: 0f4dfb4

Independent Claude reviewer, two rounds. Verdict: approve.

Round 1 (46ba5d4) found two blocking soundness problems, both fixed in 649dc98:
1. **MOPSA's assumptions were ignored.** It reports where it analysed unsoundly: an ignored `scanf` format such as
   `%lld`, its `qsort` stub, writes through an unresolved pointer, undefined functions' side effects. 14,288 reports
   had some, and small programs showed wrong "cannot fail" labels from them. Runs with assumptions now give no proofs
   (`unsound.json`).
2. **Statements over several lines.** Eva puts a statement's alarms on its first line; MOPSA puts each check on its
   own line. Now MOPSA settles only lines that hold whole statements.

Non-blocking notes applied: pointer comparisons dropped (Eva's kind is `ptr_comparison`), writes not settled in
files with `const` objects, atomic `checks.json`, "alarms" in place of "lines", and soundness qualified in the record.

Round 2 (0f4dfb4): both fixed and checked against the corpus outputs. All 218,171 tasks with a MOPSA proof come from
sound runs, and the record's numbers add up. Its non-blocking gap, a trailing `{` of a brace initializer, is closed
after the review: a trailing `{` must follow `)`, `else` or `do`. None of the 11,528 MOPSA-only proofs is affected,
so the data is unchanged.

Not done, accepted by the reviewer: a brief zombie on the `BaseException` path of `run_group`, the MOPSA version in
`run.json` read from the installed MOPSA, and no warning for a wrong `--mopsa-root`.
