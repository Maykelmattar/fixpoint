# MOPSA as a second sound analyzer for the Phase 2 tasks

## Context

On 2026-12-23 Maykel asked for more static-analysis tools "if any add more aspect about the code but they need to
have a reason to be there not a bag of tricks". Eva leaves many runtime checks unknown, so the `runtime_error`
answer "can fail" is uncertain for them. MOPSA is a second abstract interpreter, with other abstract domains, and it
is also sound. A check it proves safe cannot fail, so it can turn some of Eva's unknown answers into certain "cannot
fail" answers. Its reason to be there: the labels get more certain answers, and no new question family is needed.

## Decision

`scripts/p2/mopsa_corpus.py` runs `mopsa-c` 1.2 on every program `build_tasks.py` used, with a 60 s timeout. It
writes each program's checks to `data/p2/codenet/mopsa/<problem>/<submission>/checks.json`.
`build_tasks.py --mopsa-root` then reads them. An Eva runtime alarm counts as proved when Eva proves it, or when
every MOPSA check of its kind on its line is safe (`proved_by` in each task: `eva`, `mopsa`, or both).

MOPSA only settles the alarm kinds it checks the way Eva states them (`tasks.MOPSA_PROVES`). Small programs, run on
2026-12-24, showed three kinds where a safe MOPSA check does not prove Eva's alarm:

| kind | program | Eva | MOPSA |
|---|---|---|---|
| `index_bound` | `int a[3][3]; a[0][j]` with j in [0, 3] | `j < 3` can fail | memory access safe (inside `a`) |
| `index_bound` | `s.arr[k]`, `int arr[2]` in a struct, k in [0, 2] | `k < 2` can fail | memory access safe (inside `s`) |
| `shift` | `x << n`, x in [-5, 5] | `0 ≤ x` can fail | shift safe (amount only) |
| `signed_overflow` | `a % b` | `a / b ≤ 2147483647` can fail (INT_MIN % -1) | overflow safe |

So `index_bound` and `shift` are left out, and so is any `signed_overflow` written with `/`. The other kinds were
checked the same way. MOPSA's memory check covers null, freed and read-only memory (`mem_access`). Its overflow check
covers `+`, `-`, `*`, unary minus, `++` and the result of `<<`. Its division check covers `/` and `%`.

## Comparison with Eva

`scripts/p2/mopsa_compare.py` pairs Eva's alarms with MOPSA's checks per (file, line, kind) on the 115,866 programs
where MOPSA ran:

| Eva \ MOPSA | safe | warning | error | no check of the kind |
|---|---:|---:|---:|---:|
| valid | 653,292 | 382,876 | 139 | 820,361 |
| unknown | 37,510 | 613,697 | 353 | 361,849 |

MOPSA proves 37,510 lines' checks that Eva leaves unknown, and Eva proves far more that MOPSA does not (382,876 and
820,361). So MOPSA adds a few proofs. It does not replace Eva.

Both analyzers are sound, so neither can prove safe a check that fails on a real execution. There are 139 lines
where Eva proves an alarm valid and MOPSA reports an error of that kind. All were inspected, and none is a
contradiction:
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

`mopsa_corpus.py` ran on the 117,026 programs used, with 6 jobs and a 60 s timeout. MOPSA ran on 115,866 of them
and failed on 1,160 (`run.json`):
- 1,142 for constructs its Clang front-end or C model rejects, such as calls to undeclared functions, a `main`
  with a wrong second parameter, or a libc function redeclared with other parameters (`round`);
- 18 timeouts.

## Effect on the tasks

`build_tasks.py --mopsa-root` on the same manifest, facts and options as the Eva-only build
(`data/p2/tasks/data_card.md`):

| `runtime_error` "cannot fail" (certain) | tasks |
|---|---:|
| proved by Eva only | 517,822 |
| proved by both | 277,618 |
| proved by MOPSA only | 16,943 |
| not proved: "can fail" (uncertain) | 619,257 |
| all | 1,431,640 |

MOPSA moves 16,943 answers from uncertain "can fail" to certain "cannot fail". The certain share of `runtime_error`
rises from 55.6% to 56.7%. That is fewer than the 37,510 lines above, for three reasons:
- `index_bound` and `shift` are left out;
- a task needs its check visible in the code shown;
- each program keeps at most 50 questions per family.

On 2,500 sampled programs built with and without MOPSA, every other family is identical. Only `runtime_error` reads
MOPSA's checks. Its questions differ in 14 programs, because the cap of 50 takes certain answers first.

The Eva-only build in `data/p2/tasks-eva-only` (2026-12-23, 09:53) predates review round 2 of the
meaningful-questions rules (3ef8ffc), which changed `callers_not_shown`. So its totals differ slightly from this
build for that reason too: `runtime_error` 1,431,514 vs 1,431,640, `value_range` 1,706,429 vs 1,706,466.

## Incidents

- `mopsa-c` is a shell script around `mopsa.exe`. The timeout of `subprocess.run` killed only the script, so timed-out
  analyses kept running. On 2026-12-23 they filled the laptop's memory, and the kernel's OOM killer killed the
  desktop app three times. `mopsa.run_group` now kills the whole process group. Corpus jobs run as capped systemd
  user units.
- `mopsa-c` writes its report without truncating it. A shorter report kept the tail of an older one and failed to
  parse (58 programs, 2 of them successful runs). `run_mopsa` now deletes the old report first.
