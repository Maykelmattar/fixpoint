# Before kickoff: results (2026-12-19)

This records where checks K1 to K5 (docs/PLAN.md, "Before kickoff") stand after Part 2. docs/PLAN.md changes only with the
human's approval, so the proposed replacement for its "Results so far" block is at the end of this file.

| Check | Status | Output | Still open |
| --- | --- | --- | --- |
| K1 Novelty | done | docs/LITERATURE.md; four decision entries `docs/decisions/2026-12-19-k1-*.md` | PLAN.md wording for the PDBERT arm and ExecVerify (below) |
| K2 Tracer | partial | `src/fixpoint/tracer.py` (gdb on `gcc -O0 -g`), `scripts/trace/validate.py`, `docs/decisions/2026-12-19-k2-tracer.md`, `docs/status/k2-validation.md` | Validated: 89/100 complete traces. Open: keep step-capped traces truncated (99/100)? |
| K3 Power | partial | `scripts/power/`, `configs/power_inputs.yaml` (seed 42), `docs/decisions/2026-12-19-k3-power.md` | 3-seed runs by the human (`scripts/power/run_seeds.sh`), then `docs/power.md` |
| K4 Pilot | partial | PR 13: `experiments/K4-encoder`, `experiments/K4-llm`, both pre-registrations, `docs/cluster.md` | Human approval of the pre-registrations; cluster runs; a PrimeVul runner |
| K5 Reference facts | done | `docs/decisions/2026-12-19-k5-reference-facts.md` | CodeI/O stage-2 steps unresolved (the paper is inconsistent) |

## Findings

- **K1. The PDBERT arm needs statement-level dependence labels.** Our Frama-C From/Inout facts are function-level. A
  matched PDBERT-style arm therefore uses the same MLM objective plus statement-level control and data dependence from a
  PDG (tool fixed in M2). If coverage is too low there is no matched arm and no claim. PDBERT's checkpoint is a separate
  reference row (`2026-12-19-k1-pdbert-arm.md`).
- **K1. ExecVerify is a reproduction target, not a new arm.** E9's execution control stays CodeI/O-style I/O
  prediction on the same C programs. Adding an ExecVerify-style arm is the human's decision (`2026-12-19-k1-execverify.md`).
- **K1. CoRe and SV-TrustEval-C.** CoRe tests data dependence, control dependence and information flow. Its evaluation split is never changed.
  Overlaps are removed from training, and a run is invalidated if overlap is found after training. SV-TrustEval-C's role
  is recorded in `2026-12-19-k1-sv-trusteval-c.md`.
- **K2. A gdb tracer works on our toolchain,** with three CodeNet-specific findings:
  - GCC 14 rejects implicit declarations, which CodeNet submissions often rely on. The tracer adds `-fpermissive` to
    match the older GCC TRACED used.
  - Arrays are `KNOWN` only at 64 elements or fewer in total, all of them known; larger arrays get a 64-element preview.
  - Loops written on one line lost their iterations in 30 of 89 traces, because GDB's line table keeps one
    address per line. Reading every DWARF row (PR 20) brought this to 0 of 89.
- **K3. Small test sets limit what we can detect.** One score's test-set standard error alone is about 1.96 points on
  D2A (618 items) and 2.16 F1 points on ReVeal (4,535 items, F1 on a 1:10 class ratio). Devign (2,732 items) is about
  0.91. TRACED's gains were about 1 to 3 points, so D2A and ReVeal alone cannot separate arms of that size. This matches
  the "add seeds, or weight larger benchmarks such as PrimeVul" branch of K3. Seed variance, and so the minimum
  detectable effect, waits on the 3-seed runs.
- **K4. Both pilots are designed.**
  - LLM: Qwen3-1.7B for 10 RL steps, static-facts reward against a within-family shuffled-answer control, scored on
    the 564 held-out tasks at v0 and v10.
  - Encoder: UniXcoder for 64 steps on 256 reachability examples, MLM plus reachability against MLM alone, on ReVeal
    and 100 PrimeVul pairs.
  - Both are single-seed pipeline checks, not claims.
- **K5. The matched encoder budget is an assumption.** TRACED's accumulation of 64 is set in its DeepSpeed config. The
  script argument and command line are not published. The effective batch is 1,024, assuming DeepSpeed's accumulation
  of 64 applied and the script's default per-device batch of 8. Under that assumption, 10 epochs over 121,319 traces
  take 1,190 optimizer steps; this is an upper bound for unpacked sequences, before TRACED's sequence packing. Every
  Fixpoint encoder arm uses exactly this budget.

## Proposed replacement for docs/PLAN.md "Results so far" (needs human approval)

```markdown
**Results so far (Dec 19, 2026)**

- **K1 done.** No prior work trains on sound abstract-interpretation facts. The PDBERT-style arm uses the same MLM
  objective plus statement-level control and data dependence from a PDG (our From/Inout facts are function-level); if
  coverage is too low, no matched arm and no claim. ExecVerify is a reproduction target; E9's execution control is
  unchanged. CoRe added, with its evaluation split untouched. Entries: docs/decisions/2026-12-19-k1-*.md.
- **K2 partial.** gdb tracer on `gcc -O0 -g -fpermissive` builds, validated on 100 CodeNet programs: 89 complete
  traces matching native output, 10 beyond the 10,000-step cap, 1 native crash. Open: keep step-capped traces truncated.
- **K3 partial.** Test-set SE alone is about 2 points on D2A and ReVeal, comparable to TRACED's gains; seed variance
  and docs/power.md wait on 3-seed runs.
- **K4 prepared.** Encoder and LLM pilots pre-registered (docs/preregistration/K4-*.md); not run.
- **K5 done.** Matched encoder budget: C-only CodeNet, 121,319 examples, 10 epochs, max length 1024, effective batch
  1,024, 1,190 optimizer steps (assumes DeepSpeed accumulation 64 and the default per-device batch 8; upper bound for
  unpacked sequences), from unixcoder-base-nine. CodeI/O's
  stage-2 step count is unresolved (the paper's numbers disagree).
```

Companion edits, so docs/PLAN.md stays consistent if the block above is adopted:

- **"PDBERT-style arm" paragraph (Phase 4, around line 286).** It still says the arm trains "only on our dependency
  facts (From/Inout)". Replace that with statement-level control and data dependence from a PDG, as in K1.
- **ExecVerify paragraph (around line 301).** It still says ExecVerify's recipe "serves as the execution control for
  Fixpoint RL". Say instead that ExecVerify is reproduced as a reference, and that E9's control is CodeI/O-style I/O
  prediction unless the human adds an ExecVerify-style arm.
- **"Still open" list (around lines 509 to 512).** Drop the TRACED corpus-size and steps item, which K5 resolved. Keep
  SemCoder's item until its budget is checked against the repository.
