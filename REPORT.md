# Report: code-bench + Fixpoint

Status as of Saturday 2026-10-31, 11:30. Unattended sessions refresh this file over the weekend; the detailed, dated log is in `HANDOFF.md`.

## What works, with numbers

### code-bench (`~/Workspace/code-bench`): benchmarks run their authors' way

| Check | Result | Reference |
|---|---|---|
| TRACED D2A, TRACED checkpoint (TRACED's own scripts, CodeXGLUE scorer) | Acc 60.7 | paper 62.1 |
| TRACED D2A, UniXcoder | Acc 60.4 | paper 61.2 |
| TRACED Devign, TRACED checkpoint | Acc 64.6 | paper 65.9 |
| TRACED Devign, UniXcoder | Acc 65.8 | paper 65.3 |
| TRACED ReVeal, TRACED checkpoint | F1 45.1 | paper 50.4 |
| TRACED ReVeal, UniXcoder | F1 44.1 | paper 47.4 |
| Official CRUXEval-O, Qwen2.5-Coder-1.5B-Instruct (800 × 10, T=0.2) | pass@1 33.7, pass@5 38.9 | — |
| EvalPlus HumanEval / HumanEval+, same model, greedy | 73.2 / 66.5 | leaderboard 70.7 / 66.5 |
| LiveCodeBench code generation, same model (7B's prompt style), 182 problems from 2025 on, n=1 | pass@1 10.4 | — |
| SWE-bench Verified harness, gold patch (`psf__requests-1142`) | resolved | — |
| mini-swe-agent + vLLM tool calls (Qwen3-1.7B) | real tool calls in the instance container | — |

All reproductions use seed 42, one run each. ReVeal lands 3 to 5 F1 points below the paper for both models. We train on 13,599 rows instead of 15,867, because TRACED released no validation split and we carve one out of train. POJ-104 at the paper's batch size needs more than 8 GB of GPU memory, so it runs on the cluster.

LiveCodeBench needed three fixes to run here. The wrapper called `conda run`, which swallowed `--n`. It also passed `--custom_output_file`, which is an input in LiveCodeBench, so `NAME` was ignored and a fine-tuned run would have overwritten its base model's outputs. And the env needed pins: `anthropic==0.125.0` (LiveCodeBench imports `HUMAN_PROMPT`, gone in 1.0) and `datasets==3.6.0` (code generation loads through a dataset script, dropped in datasets 4). CRUXEval inference still works after the downgrade (50-problem check). Upstream's **code execution** and **test output prediction** scenarios crash for every Qwen model (no prompt branch for its `CodeQwenInstruct` style), so only code generation runs for Qwen. Code execution is the closest LiveCodeBench task to ours. Running it needs either a small patch to the pinned harness (a deviation to document) or a non-Qwen base model.

### Fixpoint (`~/Workspace/fixpoint`): static facts → training tasks

- **Frama-C plugin.** Dumps Eva's per-statement values, pointer targets, branch feasibility, reachability and loop statistics, plus From/Inout dependencies. RTE makes every potential runtime error an assertion, which Eva and WP then prove or leave unknown. Three more fact sources: MOPSA (second sound analyzer, `--tools …,mopsa`), Loop plugin bounds, and Nonterm (loops no execution leaves; facts only, no task family yet).
- **Targets.** 2048 plus 17 analyses from 14 open-source-case-studies projects in your OSCS checkout (read only). The importer takes only the analyses a project lists in `TARGETS`, so hiredis' tcp/unix variants, which Eva does not finish within an hour, are skipped. All 18 extract. mini-gmp yields few facts: Eva finds an invalid shift early and most of the test is dead. All facts come from one extraction with Eva, WP, the Loop plugin (loop bounds), Nonterm, and MOPSA on the 64-bit targets. Nonterm finds 9 facts (kilo, monocypher, qlz). They hold under Eva's assumptions, so a statement after an alarm Eva cannot rule out can look non-terminating.
- **Tasks.** 8 families, every answer from an analyzer. `certain` marks answers that follow from soundness: proofs, dead code, impossible branches. Split by project: 3,060 training tasks, 564 eval tasks (2048, semver, khash held out). Every gold answer scores 1.0 through the `verifiers` taskset `static-facts`.
- **Training.** prime-rl is pinned and installed, static-facts is installed in its environment, and the RL configs (`training/rl.toml`, `smoke.toml`, `local.toml`) resolve in a dry run.
- **Images.** The analyzer image recipe builds in a clean Ubuntu 24.04 container: Frama-C 32.1 and MOPSA 1.2 from opam, plugin built, 6,690 facts extracted from 2048 with Eva, WP and MOPSA. The training image builds on prime-rl's published image for the pinned commit.
- **Facts and tasks per target** (one extraction; tasks capped at 50 per family and target):

  | target | facts | tasks | | target | facts | tasks |
  |---|---|---|---|---|---|---|
  | 2048 (eval) | 1,398 | 245 | | libspng-example | 7,768 | 292 |
  | genann | 9,782 | 303 | | mini-gmp | 345 | 64 |
  | hiredis-format | 5,614 | 250 | | monocypher | 20,311 | 340 |
  | jsmn-example | 1,449 | 296 | | qlz-decompress | 471 | 109 |
  | jsmn-main | 1,889 | 83 | | qlz-stream-decompress | 499 | 111 |
  | kgflags-full_api | 274 | 72 | | semver (eval) | 2,550 | 281 |
  | kgflags-simple | 91 | 35 | | solitaire | 2,113 | 301 |
  | khash (eval) | 990 | 38 | | stmr | 3,217 | 185 |
  | kilo | 4,222 | 246 | | tweetnacl-usable | 3,646 | 373 |

  WP aborts on hiredis, kilo, libspng, mini-gmp, monocypher and stmr (unimplemented features); their Eva facts are kept. MOPSA runs locally only on the 64-bit targets (genann, stmr).
- **Static-facts baseline, Qwen3-1.7B** (100 eval tasks, thinking mode, 4,096 output tokens, T=0.6; `scripts/eval_summary.py`):

  | family | episodes | reward | always the common answer |
  |---|---|---|---|
  | reachability | 21 | 0.857 | 1.000 |
  | local_safety | 16 | 0.625 | 0.812 |
  | branch | 16 | 0.406 | 0.875 |
  | runtime_error | 15 | 0.400 | 0.867 |
  | loop_bound | 6 | 0.344 | — |
  | dependencies | 7 | 0.257 | — |
  | pointer_targets | 3 | 0.167 | — |
  | value_range | 16 | 0.047 | — |
  | all | 100 | 0.456 | — |

  30 of 100 episodes hit the token limit while thinking and score 0, so a larger budget (or `/no_think`) would raise the numbers. Only 10% use the requested `<answer>` tags; the rest are scored from `\boxed{}`. **The yes/no families are skewed:** a constant answer beats the model on all four. The same holds in training (runtime_error 449 of 489 "cannot fail", local_safety 281 of 306 "does not hold"), so RL could learn a constant there. This needs a decision before the cluster run: balance answers per family in `fixpoint tasks` (fewer tasks), or weight the rewards.
- **Tests.** 29 pass (`FRAMAC=$HOME/.opam/4.14.1/bin/frama-c MOPSA=$HOME/.opam/frama-c-src/bin/mopsa-c uv run pytest`).

## Not verified, and why

- **A real RL step.** prime-rl needs at least 2 GPUs (vLLM plus the trainer); this laptop has one. The first real run is `training/smoke.toml` on the cluster.
- **The training image is not built.** It is about 20 GB and needs a GPU node.
- **The baseline is small.** 100 tasks, one sample each: families have 3 to 21 episodes, so per-family numbers are rough.
- **LiveCodeBench code execution** does not run for Qwen models with the upstream harness (see above).
- **MOPSA on 32-bit targets** fails on this laptop, which lacks the 32-bit system headers. It works in the analyzer image: 5,307 MOPSA checks on 2048 inside the test container.

## Starting on the cluster

```bash
cd fixpoint
apptainer build containers/analyzers.sif containers/analyzers.def
apptainer build containers/train.sif containers/train.def
apptainer run -B $PWD:/fixpoint -B $OSCS:/oscs containers/analyzers.sif import-oscs /oscs/* --out /fixpoint/targets/oscs
OSCS=$OSCS sbatch --array=0-$(( $(ls targets/oscs/*.yaml | wc -l) - 1 )) scripts/extract.sbatch targets/oscs
apptainer exec -B $PWD:/fixpoint --pwd /fixpoint containers/analyzers.sif scripts/make_tasks.sh
sbatch scripts/train.sbatch training/rl.toml training/smoke.toml    # 3-step check first
sbatch scripts/train.sbatch training/rl.toml
scripts/export.sh runs/rl/checkpoints/step_300                      # -> weights/ for code-bench
```

code-bench then runs on the exported weights: `benchmarks/llm/{cruxeval,evalplus,livecodebench}.sh` and `benchmarks/swebench/run_agent.sh` + `evaluate.sh`. For the before/after comparison, run the base and trained models through the same scaffold.
