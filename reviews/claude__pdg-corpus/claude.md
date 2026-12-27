Reviewed: fb83874

Reviewer: a fresh Claude subagent (general-purpose), 2026-12-27. Verdict: approved, no blocking finding.

- **`scripts/p3/check_deps_rows.py`:** correct.
  - Extra rows on either side are counted with `zip_longest`.
  - A missing dependence field is counted.
  - Any other added, removed or changed key makes a row differ.
  - The exit status is non-zero on any of these counts.
  - The test's five cases each make exactly the expected counter non-zero; 5 passed.
  - A spot check of the rebuilt rows found E2's keys plus exactly the four dependence fields.
- **Numbers:** every figure in the three docs matches `pdg.summary.json`, `encoder-deps/card.json`, the row check
  and `pair_coverage.py` (94,267 / 106,732 = 88.3%; validation 4,285 / 5,048 = 84.9%; positive rates 8.3% and 6.9%).
- **Amendment 4:** the PR only adds the measurement. The denominator is the rows kept by `pretrain.process`'s TRACED
  filter after the 1,024 truncation, as the rule says, so "the condition holds" is right.
- **`--all`:** it runs every program with facts, sorted.

Nits, fixed after the review (docs and a docstring only):
- The decision record now says "apart from the four dependence fields".
- pdg_probe's docstring now names `--all` and says it ignores `--n` and `--seed`.
- A sentence now explains why card.json's counts are lower than the plugin's: only the 117,026 programs of the
  encoder files, with data pairs from `prog_data`.

Left as is: the test fixture uses lists where the data uses strings (the checker compares whole values); there is no
test for an added or dropped key (it takes the same comparison as the changed-value case); `with_pairs` is printed
for information only.

412 passed, 26 skipped; ruff clean.
