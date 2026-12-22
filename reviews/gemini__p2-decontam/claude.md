Reviewed: b3e1778e4bdef039f980a7f44ec9730952eded13

Verdict: approve. Independent review by a fresh Claude agent (Gemini quota exhausted): no blocking issues.
- Verified against real data: TRACED split port identical set-for-set to TRACED's split.py run verbatim;
  numpy and pure-Python shingles/signatures agree on 3,000 POJ-104 programs; LSH found all 631 true matches
  (J >= 0.8) among 2,500 queries over 4,998 real programs with no misses or false positives; loaders yield
  every row; CodeNet paths match no excluded project.
- Minor findings fixed in b3e1778e4bdef039f980a7f44ec9730952eded13: unresolved static-facts sources are now listed in the log; null-safe sort.
- Minor, deferred to the library-corpus PR: top-level-only project matching misses vendored layouts
  (vendor/ffmpeg/...), and file-vs-function near-dup cannot catch files containing an eval function.
- Accepted deviation: near duplicates remove the submission, not the problem (59 of 158,210 on CodeNet).
