# MOPSA as a second sound analyzer for the Phase 2 tasks

## Context

On 2026-12-23 Maykel asked for more static-analysis tools "if any add more aspect about the code but they need to
have a reason to be there not a bag of tricks". Eva leaves many runtime checks unknown, so the `runtime_error`
answer "can fail" is uncertain for them. MOPSA is a second abstract interpreter, with other abstract domains. It is
sound too, except where it reports an assumption, a place where it chose to analyse unsoundly. In a run without
assumptions, a check it proves safe cannot fail, so it can turn some of Eva's unknown answers into certain "cannot
fail" answers. Its reason to be there: the labels get more certain answers, and no new question family is needed.

## Decision

`scripts/p2/mopsa_corpus.py` runs `mopsa-c` 1.2 on every program `build_tasks.py` used, with a 60 s timeout. It
writes each program's checks to `data/p2/codenet/mopsa/<problem>/<submission>/checks.json`.
`build_tasks.py --mopsa-root` then reads them. An Eva runtime alarm counts as proved when Eva proves it, or when
every MOPSA check of its kind on its line is safe (`proved_by` in each task: `eva`, `mopsa`, or both). Four
conditions limit the MOPSA proofs.

**1. Only sound runs.** MOPSA's report lists its `assumptions`, the places where it analysed unsoundly on purpose.
A run with any assumption gives no proofs; `unsound.json` replaces its `checks.json`. Examples found in the corpus:
- it ignores a `scanf` whose format it does not support, such as `%lld`, so the arguments keep their old values;
- its `qsort` stub neither sorts the array nor calls the comparison function, and its `bsearch` does not call the
  comparison function. Eva uses the project's own models of both; MOPSA gets only the program;
- it ignores writes through a pointer it cannot resolve, and the side effects of undefined functions.

**2. Only lines that hold whole statements.** Eva puts every alarm of a statement on the line where the statement
starts; MOPSA puts each check on the line where its sub-expression starts. In `s = p[0] +` / `q[n];`, Eva's
`\valid_read(q + n)` is on the first line, and MOPSA's warning for `q[n]` on the second, so the first line alone
looks safe. MOPSA settles an alarm only when its line has balanced `()` and `[]` and ends with `;`, `}`, or a `{` that
opens a block (after `)`, `else` or `do`), not a brace initializer that goes on to the next line. Then every check of
the statement is on that line. All 11,528 MOPSA-only proofs below pass this rule; the brace-initializer case was
found in review and was not in the data. MOPSA places a check from a macro on the line that uses the macro, as Eva
does.

**3. Only the kinds MOPSA checks the way Eva states them** (`tasks.MOPSA_PROVES`). Small programs, run on
2026-12-24, showed where a safe MOPSA check does not prove Eva's alarm:

| kind | program | Eva | MOPSA |
|---|---|---|---|
| `index_bound` | `int a[3][3]; a[0][j]` with j in [0, 3] | `j < 3` can fail | memory access safe (inside `a`) |
| `index_bound` | `s.arr[k]`, `int arr[2]` in a struct, k in [0, 2] | `k < 2` can fail | memory access safe (inside `s`) |
| `shift` | `x << n`, x in [-5, 5] | `0 ≤ x` can fail | shift safe (amount only) |
| `signed_overflow` | `a % b` | `a / b ≤ 2147483647` can fail (INT_MIN % -1) | overflow safe |
| `mem_access` | `*pc = 2`, pc to a `const` global | `\valid(pc)` can fail | memory access safe |
| `ptr_comparison` | `p + m == q` | alarm | no check |

So `index_bound`, `shift` and pointer comparisons are left out, and so is a `signed_overflow` written with `/`. A
write (`\valid(...)`) is not settled in a file that declares anything `const`. MOPSA's memory check does cover null
and freed memory and string literals. Its overflow check covers `+`, `-`, `*`, unary minus, `++` and the result of
`<<`. Its division check covers `/` and `%`.

**4. Recursion** loses MOPSA its soundness too, but it reports that as an assumption (1), and Eva fails on recursive
programs here, so none of them reach the tasks.

## Comparison with Eva

`scripts/p2/mopsa_compare.py` pairs Eva's alarms with MOPSA's checks per (file, line, kind) on the 102,720 programs
with a sound MOPSA run:

| Eva \ MOPSA | safe | warning | error | no check of the kind |
|---|---:|---:|---:|---:|
| valid | 564,138 | 315,746 | 81 | 687,672 |
| unknown | 29,153 | 493,817 | 135 | 279,340 |

The counts are alarms. MOPSA proves 29,153 alarms that Eva leaves unknown, and Eva proves far more that MOPSA does not
(315,746 and 687,672). So MOPSA adds a few proofs. It does not replace Eva.

Both analyzers are sound here, so neither can prove safe a check that fails on a real execution. Eva proves 81 alarms
valid where MOPSA reports an error of that kind. They are among the 139 such alarms of a first comparison that also
counted unsound runs. All 139 were inspected, and none is a contradiction:
- Most are another check of that kind on the same line, which the per-line pairing cannot tell apart:
  - the lower bound of an access whose upper bound Eva proved;
  - another index of the same access, such as `n - 1` wrapping when `n = 0` in `dp[n - 1][sum][ki]`, while Eva
    proved `sum < 3`;
  - another division on the line, such as `x / k` twice, where Eva proves the second after the first.
- Some are conversions MOPSA counts as overflow, which C does not make undefined: `255` to `signed char`,
  `(h - 1)` of an unsigned type to `long`, or a constant too large for `int`.
- In a few, MOPSA's error holds only in a context it cannot rule out. A MOPSA error means the check fails whenever
  that context is reached, not that a real execution reaches it. In p03212/s231990528, MOPSA does not read the
  string literal in `"0  3 5 7  "[d] == ' '`, which skips `d = 1`. So for MOPSA, `d = 1` reaches `1LL << ((d - 3) / 2)`
  with shift position -1, while Eva shows `d` in {3, 5, 7} there.

Neither direction of these disagreements reaches the labels. `build_tasks` uses only MOPSA's safe checks, for the
kinds above.

## Runs

`mopsa_corpus.py` ran on the 117,026 programs used, with 6 jobs and a 60 s timeout (`run.json`):
- 102,720 sound runs, whose checks the tasks use;
- 13,146 runs with assumptions (unsound runs), whose checks are not used;
- 1,160 failures: 1,142 for constructs MOPSA's Clang front-end or C model rejects, such as calls to undeclared
  functions, a `main` with a wrong second parameter, or a libc function redeclared with other parameters (`round`),
  and 18 timeouts.

## Effect on the tasks

`build_tasks.py --mopsa-root` on the same manifest, facts and options as the Eva-only build
(`data/p2/tasks/data_card.md`):

| `runtime_error` "cannot fail" (certain) | tasks |
|---|---:|
| proved by Eva only | 589,134 |
| proved by both | 206,643 |
| proved by MOPSA only | 11,528 |
| not proved: "can fail" (uncertain) | 624,285 |
| all | 1,431,590 |

MOPSA moves 11,528 answers from uncertain "can fail" to certain "cannot fail". The certain share of `runtime_error`
rises from 55.6% to 56.4%. That is fewer than the 29,153 alarms above, because of conditions 2 and 3, because a task
needs its check visible in the code shown, and because each program keeps at most 50 questions per family.

Only `runtime_error` reads MOPSA's checks (`tasks.candidates`). With the first version of the rule, 2,500 sampled
programs built with and without MOPSA had every other family identical. The review fixes touch only the
`runtime_error` proofs.

A first version gave 16,943 MOPSA-only proofs. It had no conditions 1 and 2, and it settled writes to const objects.
The review showed these gaps unsound on small programs. In the task shards it sampled, 4% to 22% of those proofs
were in programs where MOPSA had ignored a `scanf` format.

The Eva-only build in `data/p2/tasks-eva-only` (2026-12-23, 09:53) predates review round 2 of the
meaningful-questions rules (3ef8ffc), which changed `callers_not_shown`. So its totals differ slightly from this
build for that reason too.

## Incidents

- `mopsa-c` is a shell script around `mopsa.exe`. The timeout of `subprocess.run` killed only the script, so timed-out
  analyses kept running. On 2026-12-23 they filled the laptop's memory, and the kernel's OOM killer killed the
  desktop app three times. `mopsa.run_group` now kills the whole process group. Corpus jobs run as capped systemd
  user units.
- `mopsa-c` writes its report without truncating it. A shorter report kept the tail of an older one and failed to
  parse (58 programs, 2 of them successful runs). `run_mopsa` now deletes the old report first.
