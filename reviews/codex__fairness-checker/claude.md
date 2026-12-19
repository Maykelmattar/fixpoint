# Claude review: codex/fairness-checker (T2, risk high)

VERDICT: REQUEST_CHANGES

Checked: budget keys at any depth (allowed prefix cannot cover a budget key; `selection` and `seeds` are budget
segments), includes confined to the repo with cycle detection, manifests matched against the base policy, input
errors reported. 93 tests pass with the dashboard.
1. blocker (agree with Gemini): `selection.split` present in one arm and missing in another must fail. The spec's
   "missing selection.split is a warning" means missing in every arm; that ambiguity was mine. Remove the
   MISSING filter and add Gemini's test.
2. minor (agree): `merge()` must not mutate shared (aliased) mappings; deep-copy before merging; test with a YAML alias.
3. minor (agree): a manifest outside the repo is a reported problem, not an exception that hides later manifests; test.

## Round 2 (Gemini round 2: nested mappings at data.manifest / selection.split; budget keys inside lists of tables; bool vs int in containers)
VERDICT: REQUEST_CHANGES. Round-1 findings fixed. Agree with all three new findings; the list-of-tables one is real
for training/rl.toml (`[[orchestrator.train.source]]`). Fix generically:
1. `flatten` also descends into lists, keyed `a.b[0].c`; `is_budget_key` strips `[n]` before matching segments, so
   budget keys inside lists can never be exempted by an `allowed_differences` prefix.
2. `data.manifest` and `selection.split` are checked by exact key or as prefix (`data.manifest.*`,
   `selection.split.*`): a mapping at `data.manifest` is "expected a path"; any `selection.split*` value containing
   test fails.
3. Leaf comparison is type-strict (bool is not int) at every depth, also in check_seeds.
Tests: Gemini's three reproductions, each failing; all earlier tests still pass.

## Round 3 (Gemini round 3)
VERDICT: REQUEST_CHANGES. Round-2 findings fixed (lists flattened with positions, nested manifest/split, type-strict).
1. major (agree): trailing `/**` must also match the bare directory (`targets/oscs/khash/` normalizes to
   `targets/oscs/khash`). Expand trailing `/**` in `patterns()`; tests: `targets/oscs/khash/`, `data/nginx`, and the
   negative `targets/oscs/khash_other/main.c`. The same fix lands in the dashboard and high_risk_paths.py on the setup PR.
2. minor (agree, cheap): `budget_segments` must be a nonempty list of nonempty strings; each protected_data category
   a nonempty list of strings; otherwise ValueError (reported, never a traceback). Tests for both.

## Round 4 (final)
VERDICT: APPROVE
Trailing `/**` matches the bare directory; policy files validated; merged with the current setup branch (148 tests).
Gemini approves (reviewed e764f54). Its two one-line minors (group id from the resolved path; empty protected-data
globs rejected) are applied in this final commit.
