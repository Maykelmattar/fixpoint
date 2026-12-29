# Fixpoint: static-analysis pretraining for code LLMs, research plan

Dec 18, 2026 · @Maykel

## Overview

Fixpoint tests whether training code models to reproduce the results of sound static analyzers (value ranges, reachability, branch feasibility, runtime-error proofs, dependencies, pointer targets, loop bounds) makes them better at code tasks. It is the static counterpart of TRACED, which taught the same kind of knowledge from execution traces. Static facts need no inputs and no execution, cover all executions at once, and “never happens” answers are proofs.

**Hypothesis.** A model trained to mimic Frama-C (Eva, WP, RTE, From/Inout, Loop, Nonterm) and MOPSA learns program semantics that transfer to downstream code understanding, at least as well as execution-aware training, for the same model, data and compute.

**Target venue:** a software-engineering conference (ICSE, FSE or ASE), with no fixed deadline. The paper is ready when every comparison has its control, its seeds and its reproduction; no ablation is cut for time. The encoder comparison with TRACED is the headline result; the LLM regime strengthens it.

**Two regimes, because the state of the art lives in two places:**

1. **Encoder regime (TRACED-comparable).** Continue pretraining UniXcoder, the same initialization TRACED used, with static-fact objectives. Fine-tune with TRACED’s own scripts on POJ-104, Devign, ReVeal and D2A. This is the head-to-head comparison with TRACED and the CodeXGLUE baselines.
2. **LLM regime.** Train an open LLM (Qwen3 family) on static-fact tasks with SFT and RL (prime-rl, already set up). Evaluate with the official harnesses of CRUXEval, CRUXEval-X, LiveCodeBench, REval, EvalPlus and SWE-bench Verified, against the same model before training and against execution-trained models (SemCoder, CodeI/O, CWM).

**What success looks like.**

- Phase 1: official numbers reproduced within tolerance for every baseline we compare against.
- Encoder regime: Fixpoint beats UniXcoder and matches or beats TRACED on at least 3 of 4 TRACED tasks over 3+ seeds, **and** beats a control that sees the same extra C code with plain MLM (so the gain comes from the facts, not the code).
- LLM regime: Fixpoint training improves execution reasoning (CRUXEval, REval) over the base model and over a compute-matched control, without hurting code generation (EvalPlus).
- A negative result, cleanly measured, is also publishable: prior work found that training on syntactic analysis tasks (AST, call graph, data-flow graph) did not transfer ([Su and McMillan, 2025](https://arxiv.org/html/2505.12118)). Semantic, sound facts are a different signal, and the plan is built to tell the two apart.

## Fairness rules for every decision

Every comparison changes one thing only, the training signal, and every number is measured by us under the same conditions. When a decision comes up that this plan does not settle, it is resolved by these rules and recorded in the decision log.

1. **Same base, same budget.** Arms in one comparison share the initialization, training steps or tokens, data size, compute and decoding settings. Only the training signal differs (static facts, execution, plain code, shuffled answers).
2. **Reproduce before comparing.** A baseline enters a results table only after our harness reproduces its published number within tolerance (Phase 1). If it does not, the table shows both the published and our number, and the text says why they differ.
3. **Before and after on published models.** For each existing model we train, report four numbers: its published score, our reproduction, after Fixpoint training, and after the matched control. Gains are measured against our reproduction and against the control, never against the published number.
4. **Same-base comparisons with prior methods.** Wherever a prior method released checkpoints, Fixpoint is trained on the same base and compared with that checkpoint through our harness: TRACED on UniXcoder; CodeI/O on Qwen2.5-Coder-7B, LLaMA-3.1-8B and DeepSeek-Coder-V2-Lite (its released bases); SemCoder on DeepSeek-Coder-6.7B-base.
5. **Benchmark data never trains our method.** Fact extraction uses public code corpora (CodeNet, open-source C projects, SV-COMP). A benchmark’s own train split is used only for that benchmark’s fine-tuning step, identically for every arm, as TRACED does. Test splits and LLM benchmark items never enter pretraining, mid-training, SFT or RL data; decontamination is enforced and logged.
6. **Matched data size for the head-to-head.** The main TRACED comparison uses a training corpus of the same size as TRACED’s pretraining data. Larger Fixpoint corpora are reported separately, as a scaling result (E12).
7. **Pre-registration.** Before each experiment, its hypothesis, arms, seeds, primary metric and statistical test are committed to `docs/preregistration/<experiment>.md`. Anything decided after seeing results is labeled exploratory.
8. **Fixed selection rules.** Checkpoints and hyperparameters are chosen by a validation rule fixed in advance, the same for every arm. No picking the best test-set checkpoint.
9. **Everything reported.** Every arm and seed, including null and negative results, goes into the paper or its appendix.
10. **Generality needs two families.** A claim about LLMs in general needs the effect on at least two model families (for example Qwen and LLaMA).
11. **Decision log.** Every methodological decision (data, hyperparameters, deviations from upstream) is written to `docs/decisions/` with the alternatives considered and the reason, and reviewed by you.

## Research questions

The paper is organized around nine questions; each has a prediction committed before its experiments run, so a wrong prediction is reported as such.

**The central idea: two kinds of semantic question.** A trace answers “what happens on this input”. A sound analyzer answers “can this happen on some input” or “never on any input”. Benchmarks split the same way:

- **All-or-some-executions tasks:** vulnerability detection (Devign, ReVeal, D2A, PrimeVul), REval coverage and reachability, the static-facts families.
- **Input-specific tasks:** CRUXEval output and input prediction, LiveCodeBench code execution, TRACED’s execution estimation, REval program state for a given input.

Before any result, each benchmark is assigned to one class in `docs/preregistration/task-classes.md`, with the reason.

| RQ | Question | Pre-registered prediction | Experiments |
| --- | --- | --- | --- |
| RQ1 Effectiveness | Does training on static facts improve code understanding over the same model with matched controls? | Yes on all-or-some-executions tasks, for both the encoder and the LLM | E2, E7 |
| RQ2 Complementarity | Which signal helps which task, and does combining them help more? | Static facts win on all-or-some-executions tasks, execution wins on input-specific tasks, the combination is at least as good as the better one on each, and Fixpoint on top of an execution-trained model improves it on all-or-some-executions tasks without losing its input-specific skills | E3, E9, E14, E25 |
| RQ3 What is learned | Do internal representations encode program semantics after training? | Linear probes on hidden states decode value ranges, reachability and branch feasibility better than for the base model and the controls | E15 |
| RQ4 Semantics or analyzer artifacts | Does the model learn what programs do, or what the analyzer says, including its false alarms? | Trained on all facts, it copies a measurable share of Eva’s false alarms; `certain`-only training copies fewer | E16 |
| RQ5 Robustness | Are predictions stable under changes that keep meaning, and do they change under changes that alter it? | Fixpoint is more invariant to meaning-preserving edits and more sensitive to meaning-changing edits than the base and the execution control | E17 |
| RQ6 Generalization | How far does it reach: unseen projects, longer code, deeper call chains, other languages? | Accuracy falls with interprocedural depth; transfer to C++ is stronger than to Python | E18 |
| RQ7 Consistency and calibration | Are answers to related questions logically consistent, and is confidence calibrated? | Fixpoint is more consistent and better calibrated than the base, because proved and unknown answers are explicit in training | E19 |
| RQ8 What drives the effect | Which facts, analyzers, precision levels, data sizes and training formats matter? | Value ranges and runtime-error facts carry most of the transfer; returns grow with data then flatten | E4 to E6, E8, E12, E20 |
| RQ9 Side effects and downstream behavior | Does it cost general coding ability, and does it change how agents work on real tasks? | No regression on code generation beyond seed noise; on SWE-bench, better fault localization and fewer wasted test runs | E10, E11, E21 |
| RQ10 Better starting point | Is a Fixpoint-trained LLM a better starting point for fine-tuning on widely used tasks such as vulnerability detection? | Yes on PrimeVul and on vulnerable-versus-patched pairs, with the largest gains when task data is scarce; smaller gains on clone detection | E22, E23, E24 |

## Core paper and extensions

The core is a complete paper on its own; extensions add depth without blocking it. Work on the core comes first, and nothing in an extension may delay a core result.

| Part | Contents | Answers |
| --- | --- | --- |
| Core | Phase 1 reproductions; Phase 2 data with soundness check; encoder head-to-head with all four arms plus the combined arm and TRACED + Fixpoint (E25); one LLM same-base pair (Qwen2.5-Coder-7B against CodeI/O’s checkpoint) with format and execution controls, and Fixpoint on top of that checkpoint (E25); the downstream fine-tuning study (E22 to E24) on PrimeVul and the vulnerable-versus-patched pairs for that same model; fact-family, `certain`-only and precision ablations; robustness suite; analyzer-artifact test | RQ1, RQ2, RQ4, RQ5, part of RQ8 |
| Extension A | The other same-base pairs (LLaMA-3.1-8B, DeepSeek-Coder-V2-Lite, SemCoder’s base), each with Fixpoint on top of the released checkpoint (E25) | RQ1 and RQ2 across families |
| Extension B | Probing, consistency and calibration studies | RQ3, RQ7 |
| Extension C | Generalization by depth, size and language; data-scale curves; training-format ablations | RQ6, rest of RQ8 |
| Extension D | SWE-bench and agent behavior analysis | RQ9 |
| Follow-up paper | Python facts through MOPSA | Separate work |
| Extension E | Downstream fine-tuning on the other models (LLaMA-3.1-8B, DeepSeek-Coder-V2-Lite, SemCoder’s base, a Mistral model) and the other tasks (Devign, ReVeal, D2A, POJ-104) | RQ10 across families and tasks |

## Before kickoff

Five checks run before any expensive training; each can change the plan, so their results are written into this document and the decision log before M1 continues.

| # | Check | Output | Changes the plan if |
| --- | --- | --- | --- |
| K1 | **Novelty check.** Systematic search for prior work training models on static-analyzer results (alarm prediction, neural abstract interpretation, LLMs fine-tuned on Infer, CodeQL or Frama-C output) | `docs/LITERATURE.md`; Related work updated | Someone already trained on sound analyzer facts: reposition the contribution around what they did not do |
| K2 | **C execution tracer.** The execution control, the combined arm and TRACED’s objectives on our corpus need traces of C programs (values per line, branch coverage) for CodeNet inputs. TRACED’s tracer is marked work-in-progress | A working tracer (instrumentation or debugger based) validated on 100 programs, or a documented fallback | No reliable tracer: those arms use TRACED’s released checkpoint only, stated as a limitation |
| K3 | **Power analysis.** Smallest effect each benchmark can detect with 3 seeds at 80% power, from our seed variance and test-set size | `docs/power.md` with a seeds-per-benchmark table | Detectable effect larger than plausible gains (TRACED’s were about 1 to 3 points): add seeds, or weight larger benchmarks such as PrimeVul |
| K4 | **Pilot.** Small encoder run (reduced corpus, one seed) on ReVeal and a PrimeVul subset; first real RL steps on Qwen3-1.7B with balanced tasks | Pilot report: does any signal appear, do the pipelines hold up at scale | No signal at all: revisit objectives (granularity, families) before the full runs |
| K5 | **Confirm reference facts.** TRACED’s pretraining corpus size, steps and hardware; SemCoder’s base model and training budget; CodeI/O’s training budget per base | Values recorded in the decision log | They set the matched budgets for fairness rules 1, 4 and 6 |

**Results so far (Dec 18, 2026)**

- **K1 done.** No prior work trains on sound abstract-interpretation facts. Closest: PDBERT (static dependency pretraining, positive transfer to vulnerability tasks) and Su and McMillan (syntactic analysis tasks, no reliable transfer). Consequences: a PDBERT-style arm in the encoder study and CoRe added to the benchmarks. Full review in `docs/LITERATURE.md`.
- **K5 mostly done.** TRACED pretrains on C only: 1,805 CodeNet problems (95 held out), 121,319 traces (at most 200 per problem), inputs from CodeNet, programs built with `gcc -O0 -g` and traced with gdb, 10 epochs, max length 1024, learning rate 2e-5 or 5e-5, two RTX 3090s. Its batch size and step count are not reported (its repository uses 2 GPUs with gradient accumulation 64). SemCoder: DeepSeek-Coder-6.7B-base, 93.4k samples (SemCoder-S 214.1k), 2 epochs, batch 512, context 2048. CodeI/O: 3.52M samples, one epoch at batch 1024, then an unreleased 1.18M-sample instruction stage; checkpoints released for Qwen2.5-Coder-7B, LLaMA-3.1-8B and DeepSeek-Coder-V2-Lite. Still to check against the PDFs: TRACED’s effective batch and steps, and CodeI/O’s stage-2 step count, where the paper’s numbers disagree.
- **Matched budget for the head-to-head (fairness rule 6):** C-only CodeNet programs, about 121k training examples, 10 epochs, maximum length 1024, from unixcoder-base-nine.
- **K2 informed.** TRACED traced `gcc -O0 -g` builds with gdb, so a gdb-based tracer is the proven route for our execution arms.

## Current state of the repository

The pipeline from C code to trainable tasks works end to end locally; what is missing is scale, a fair encoder comparison and the first real training runs. Status taken from `README.md`, `REPORT.md` and `HANDOFF.md` (last updated 2026-10-31).

**Done and verified**

| Area | State |
| --- | --- |
| Fact extraction | OCaml Frama-C plugin dumping Eva, From and Inout results; RTE assertions proved by Eva and WP; MOPSA, Loop plugin bounds and Nonterm as extra sources; Apptainer analyzer image builds (Frama-C 32.1, MOPSA 1.2) |
| Targets | 2048 plus 17 analyses from 14 open-source-case-studies projects; all 18 extract |
| Tasks | 8 families (value\_range, branch, reachability, runtime\_error, local\_safety, dependencies, pointer\_targets, loop\_bound); 3,060 train and 564 eval tasks, split by project (2048, semver, khash held out); every gold answer scores 1.0 |
| Training | prime-rl pinned; `static-facts` verifiers taskset; RL configs resolve in a dry run (Qwen3-4B, 300 steps, batch 256, group 8) |
| code-bench | TRACED scripts with CodeXGLUE evaluators; official CRUXEval, EvalPlus, LiveCodeBench and SWE-bench harnesses wrapped |
| Reproductions (seed 42, one run) | D2A Acc: TRACED 60.7 vs paper 62.1, UniXcoder 60.4 vs 61.2. Devign Acc: TRACED 64.6 vs 65.9, UniXcoder 65.8 vs 65.3. ReVeal F1: TRACED 45.1 vs 50.4, UniXcoder 44.1 vs 47.4 |
| LLM harness checks | Qwen2.5-Coder-1.5B-Instruct: CRUXEval-O pass@1 33.7; EvalPlus 73.2 / 66.5 (leaderboard 70.7 / 66.5); LiveCodeBench code generation 10.4 |
| Baseline on static-facts | Qwen3-1.7B: mean reward 0.456; reachability 0.86 down to value\_range 0.05; 30 of 100 episodes ran out of tokens |

**Open issues found in the repo**

- **Answer skew.** A constant answer beats Qwen3-1.7B on all four yes/no and branch families (for example, 94 of 98 eval runtime checks “cannot fail”). RL would learn the constant. Must be fixed before any training (Phase 2).
- **Data scale.** 3,060 tasks from 15 projects is enough for an RL probe, far too little for pretraining an encoder or mid-training an LLM.
- **ReVeal gap** of 3 to 5 F1 points, partly from the carved-out validation split.
- **POJ-104** not reproduced yet (needs more than 8 GB of GPU memory).
- **TRACED’s execution-estimation task** (path and value prediction on CodeNet) is not in its release; it is regenerated with our TRACED-compatible gdb collector (K2) and always reported.
- **LiveCodeBench code execution** crashes for every Qwen model in the upstream harness.
- **No real training step yet**: prime-rl needs at least 2 GPUs; the training image is not built.

## Related work and baselines

The closest work teaches models program behavior from **execution**; Fixpoint teaches it from **sound static analysis**. Every row below is either a baseline we run or a reference point we cite.

| Work | Signal | Model | Evaluated on | Role here |
| --- | --- | --- | --- | --- |
| [TRACED](https://arxiv.org/abs/2306.07487) (ICSE 2024) | Execution traces of C programs (CodeNet; values and coverage per line, traced with gdb) | UniXcoder-base-nine, continued pretraining | Execution estimation (path, values), POJ-104, Devign, ReVeal, D2A | Main encoder baseline; same init as ours |
| [PDBERT](https://arxiv.org/abs/2402.00657) (ICSE 2024) | Static control- and data-dependence prediction as pretraining | Encoder | Vulnerability detection, classification, assessment | Closest static precedent with positive transfer; matched encoder baseline |
| UniXcoder, CodeBERT, GraphCodeBERT, [CODE-MVP](https://arxiv.org/abs/2205.02029) | Static text, AST, data flow, control flow, types | RoBERTa-size encoders | CodeXGLUE and similar | Structure-aware baselines; isolated static signals gave about 1 to 2 points |
| [SemCoder](https://arxiv.org/abs/2406.01006) (NeurIPS 2024) | Execution as natural-language monologues (PyX, Python) | DeepSeek-Coder-6.7B-base | EvalPlus, LiveCodeBench, CRUXEval, LCB execution | Execution-trained LLM; same-base comparison |
| [CodeI/O](https://arxiv.org/abs/2502.07316) (ICML 2025) | Executed input/output prediction with chain-of-thought (3.52M samples) | Qwen2.5-Coder-7B, LLaMA-3.1-8B, DeepSeek-Coder-V2-Lite, Gemma-2-27B | 14 reasoning benchmarks incl. CRUXEval | Same-base comparisons; its baseline design (same data volume, same stage 2) is our template |
| [ExecVerify](https://arxiv.org/html/2603.11226v1) (2026) | RL with rewards verified against interpreter traces | Qwen2.5-Coder-7B | CRUXEval, LiveCodeBench execution, REval | Strongest recent execution-RL method; LLM execution control and baseline |
| [TracePile](https://arxiv.org/html/2510.23629v1) (2025) | About 2.6M step-by-step execution traces in continued pretraining | LLaMA and Qwen models | CRUXEval, LiveCodeBench | Execution mid-training reference; gains uneven across models |
| [CWM](https://arxiv.org/abs/2510.02387) (Meta, 2025) | Python execution traces and agentic trajectories in mid-training | 32B LLM | CRUXEval, SWE-bench and others | Upper reference only (needs at least 80 GB of GPU memory) |
| [ProGraML](https://arxiv.org/abs/2003.10536) (ICML 2021) | Reproducing compiler analyses (reachability, dominators, liveness) | Graph neural network on LLVM IR | The analyses themselves | Shows analyses are learnable; no transfer study |
| [Do Code LLMs Do Static Analysis?](https://arxiv.org/html/2505.12118) (2025) | Syntactic analysis tasks: AST, call graph, data-flow graph | Jam-350M, CodeLlama-13B | Summarization, translation, generation | Main null result to distinguish ourselves from |

The literature review (`docs/LITERATURE.md`, Dec 18, 2026) found no prior work training a code model on sound abstract-interpretation facts (value ranges, reachability, runtime-error proofs) or on Frama-C or MOPSA output, and no matched comparison of static facts against execution traces. Two results frame the contribution: PDBERT shows static dependency objectives can transfer to vulnerability tasks, and Su and McMillan show syntactic analysis tasks do not transfer reliably. Fixpoint must show that semantic, sound facts add value beyond dependency objectives (a PDBERT-style arm) and beyond syntax. What else makes Fixpoint different: answers hold for **all** executions, carry proof status (`certain`), need no runnable inputs, and work on code that cannot run in isolation.

## Benchmarks

Two suites, one per regime, all run with their authors’ code, prompts and scorers (code-bench’s rule). Reference numbers come from the cited papers and leaderboards.

**Encoder suite (TRACED’s evaluation)**

| Task | Data | Metric | UniXcoder (paper) | TRACED (paper) | Status in code-bench |
| --- | --- | --- | --- | --- | --- |
| Clone retrieval | POJ-104 | MAP@R | 89.5 | 91.2 | Not run (needs cluster GPU) |
| Vulnerability detection | CodeXGLUE Devign | Accuracy | 65.3 | 65.9 | Reproduced |
| Vulnerability detection | ReVeal | F1 | 47.4 | 50.4 | Reproduced with a 3 to 5 point gap |
| Vulnerability detection | D2A | Accuracy | 61.2 | 62.1 | Reproduced |
| Execution estimation | CodeNet paths and values | Exact match per path, per value | TRACED Tables | TRACED Tables | Data not released; regenerated with our TRACED-compatible tracer (K2) and always reported |
| Vulnerability detection, realistic | [PrimeVul](https://arxiv.org/abs/2403.18624) | Pairwise accuracy, F1, VD-S | Not in TRACED | Not in TRACED | To add (Devign and ReVeal have noisy labels and train/test duplication) |

D2A’s labels themselves come from differential static analysis (Infer), so a gain there is partly expected. Report it, but do not lead with it.

**LLM suite**

| Benchmark | What it measures | Why it matters here |
| --- | --- | --- |
| CRUXEval-O and -I | Output and input prediction for short Python functions | Standard execution-reasoning benchmark; SemCoder and CodeI/O report it |
| [CRUXEval-X](https://arxiv.org/abs/2408.13001) | The same task in 19 languages, including C++ | Tests transfer within C-family languages, closer to our C training data |
| [REval](https://arxiv.org/abs/2403.16437) | Coverage, program state, execution path, output, plus incremental consistency | Intermediate states are the closest public analogue of our facts |
| LiveCodeBench code execution | Execution prediction on recent, uncontaminated problems | Needs a documented harness patch for Qwen, or a non-Qwen base |
| EvalPlus (HumanEval+, MBPP+) | Code generation | Guards against regressions |
| SWE-bench Verified | Real issue resolution, mini-swe-agent bash-only scaffold | Downstream impact; compare before/after with the same scaffold |
| static-facts eval split | Our 8 task families on held-out projects | In-distribution skill check (not a headline result) |
| PrimeVul (prompted LLM setting) | Vulnerability detection with LLMs | Links both regimes on the same task |
| CoRe (NeurIPS 2025 Datasets and Benchmarks) | Static-analysis reasoning in C/C++, Java and Python, 12,553 instances | A public test of exactly the reasoning we train for |
| SV-TrustEval-C | Structure and semantic reasoning questions on C vulnerability code | Checks reasoning about vulnerabilities, not only labels |

Reference LLM numbers to reproduce or cite: SemCoder’s NeurIPS numbers (SemCoder: CRUXEval-I 62.5, CRUXEval-O 65.1, LCB execution 59.7; SemCoder-S: 63.6, 63.9, 61.2), CodeI/O’s reported scores for each of its released bases, and the official CRUXEval, EvalPlus and SWE-bench bash-only leaderboard entries for each base model we use.

## Phase 1: Reproducing the state of the art

No Fixpoint result is reported until every baseline it is compared against reproduces its official numbers within tolerance on our hardware and harness. Most of the harness exists; this phase finishes it with multiple seeds.

**Protocol**

1. **Seeds.** Every encoder fine-tuning run uses 3 seeds (42 plus two more, fixed in config); report mean and standard deviation. One seed is not enough: D2A’s test set has 618 functions, so one accuracy point is about 6 functions.
2. **Tolerance.** A reproduction passes when the mean is within the larger of 1.0 point or 2 standard deviations of the paper’s number. A miss is investigated before moving on, and either fixed or documented with its cause.
3. **No silent deviations.** Every change to upstream code, data or hyperparameters is listed in code-bench’s README with its reason (already practiced for ReVeal’s validation split and LiveCodeBench pins).

**Work items**

| Item | Target | Notes |
| --- | --- | --- |
| POJ-104, TRACED and UniXcoder | MAP@R 91.2 and 89.5 | Cluster GPU, batch 8 as in the paper |
| Devign, ReVeal, D2A, 3 seeds each | Paper numbers above | Already within 1.5 points for Devign and D2A on one seed |
| ReVeal gap | Close or explain | Try training on the full train split with TRACED’s selection rule; report both our carved split and the full-train variant |
| CodeBERT and GraphCodeBERT on the 4 tasks | CodeXGLUE and TRACED-reported numbers | GraphCodeBERT is the syntactic-structure control |
| Execution estimation | TRACED’s reported path and value accuracy | Regenerate CodeNet traces and TRACED’s path and value tasks with the K2 collector, and run the task on every encoder arm. If TRACED’s checkpoint misses its published numbers beyond tolerance, report both and explain the difference (fairness rule 2); the task is never dropped |
| PrimeVul | Paper’s reported numbers for UniXcoder-size models | New addition; use the authors’ release and metrics |
| CRUXEval, EvalPlus | Official leaderboard entry for each base model used | EvalPlus already matches (66.5 HumanEval+) |
| LiveCodeBench code execution | Official leaderboard entry | Patch the Qwen prompt branch (document it) or pick a supported base |
| REval, CRUXEval-X | Paper numbers for one listed model | New additions |
| SemCoder checkpoint on CRUXEval | NeurIPS version: SemCoder CRUXEval-I 62.5, CRUXEval-O 65.1, LCB execution 59.7; SemCoder-S 63.6, 63.9, 61.2 | Confirms our harness against an execution-trained model |
| SWE-bench Verified | Bash-only leaderboard entry for one listed model | Same mini-swe-agent scaffold for every model |

**Exit gate:** every row passes tolerance or carries a documented, accepted explanation. The harness versions are then frozen, and later changes go through a reviewed change with re-runs of the affected baselines.

## Phase 2: Static-fact data at scale

The data must grow by two to three orders of magnitude, stay sound, and be balanced before any model sees it. Extraction is CPU-only and parallel, so it runs as cluster array jobs with the existing analyzer image.

**Corpora**

| Source | Why | How it is analyzed |
| --- | --- | --- |
| Project CodeNet, C submissions | Complete programs with `main`; the same source family as TRACED’s execution data, which keeps the comparison fair | Whole-program Eva from `main`, standard input treated as unknown (sound over-approximation) |
| C libraries (for example Debian packages, popular GitHub C projects) | Real-world code, closer to the vulnerability benchmarks | Eva in library mode (`-lib-entry`: any calling context allowed by the types) plus WP per function |
| SV-COMP C benchmarks | Programs with known verification verdicts | Extraction plus a sanity check that our facts agree with the official verdicts |
| open-source-case-studies (existing) | Curated analyses with hand-tuned settings | Already extracted; keeps its role as the held-out evaluation source |

**Decontamination (before any training)**

- Remove every project that appears in an evaluation set: FFmpeg and QEMU (Devign), Chromium and Debian packages used by ReVeal, D2A’s projects, PrimeVul’s projects, and the held-out static-facts projects.
- Near-duplicate filter (MinHash on normalized tokens) between the training corpus and every evaluation set, including POJ-104 and CodeNet problems used for execution estimation.
- Log what was removed and why, so the filter itself can be reviewed.

**Quality controls**

1. **Balance answers per family.** Sample so that no yes/no or branch family has a majority class above 60% in training, and keep the natural rate as metadata. Report the always-majority baseline next to every model score.
2. **Soundness spot check.** On CodeNet programs that come with test inputs, run them and check that every observed value lies inside Eva’s range and every executed line is marked reachable. A violation means an analyzer configuration bug (machdep, libc stubs), not a model problem; fix it before training.
3. **Precision tracking.** Record the Eva precision level for each fact. Measure how wide Eva’s ranges are compared with observed values, so we know how much over-approximation the model is being taught.
4. **Certainty labels.** Keep the `certain` flag (proofs, dead code, impossible branches). It is an ablation axis in Phase 4.
5. **Analyzer failures.** Keep Eva facts when WP aborts (current behavior); drop targets where Eva stops early on an alarm and most code becomes dead (the mini-gmp pattern), using a dead-code ratio threshold.

**Outputs**

- `facts.jsonl` per target, versioned with analyzer versions and settings.
- Encoder pretraining data: token-aligned labels (Phase 3).
- LLM data: balanced question/answer tasks (existing format) and annotated-code documents (Phase 3).
- A data card: counts per family, per source, answer balance, precision levels, decontamination log.

**Exit gate:** soundness spot check passes on at least 1,000 executed programs; every family balanced; decontamination log reviewed; the corpus reaches TRACED’s pretraining size for the head-to-head (fairness rule 6), with the larger corpus for E12 built separately.

## Phase 3: Training objectives and recipe

Each regime gets the objective that best matches how its baseline was trained, so differences come from the signal (static facts versus execution), not from the recipe.

**Encoder regime: Fixpoint-UniXcoder**

- Initialization: `unixcoder-base-nine`, exactly as TRACED.
- Objectives, trained jointly as in TRACED’s multi-task setup:
  - Masked language modeling on the same code (keeps general code knowledge).
  - Value-range prediction at each variable occurrence: quantized categories (for example negative, zero, positive, both signs, constant value, unbounded), mirroring TRACED’s quantized value labels.
  - Branch feasibility per condition: only true, only false, both, unreachable.
  - Statement reachability.
  - Runtime-check status per RTE assertion: proved safe, may fail, dead.
  - Pointer targets and dependencies as pairwise token classification (variable occurrence to candidate variable).
- Same pretraining budget (steps, batch, sequence length) as TRACED reports, so compute is matched.
- Fine-tuning afterwards uses TRACED’s scripts unchanged (Phase 1 harness).

**LLM regime: Fixpoint-Qwen**

1. **Mid-training on annotated code (new).** Documents where code is interleaved with analyzer facts as structured comments, for example an ACSL-style comment stating the range of `x` before a line. Next-token loss on code and annotations. This is the static analogue of CWM’s trace mid-training and SemCoder’s monologues.
2. **Supervised fine-tuning on question/answer tasks** (existing 8 families, balanced), with short rationales optional and kept off by default.
3. **RL with verifiable rewards** through prime-rl on the existing `static-facts` taskset: scores already defined per family (IoU for ranges, F1 for sets, exact for yes/no, relative error for bounds). Balanced tasks (Phase 2); reward also reported against the always-majority baseline.
4. Base models: Qwen3-1.7B for development and ablations (existing setup, fits the local GPU for evaluation); then the same-base pairs from fairness rule 4 at 7 to 8B (CodeI/O’s three released bases and SemCoder’s base), so at least two model families are covered.

**Things to fix in the RL setup before the first run**

- 30% of baseline episodes ran out of tokens while thinking: raise the token budget or use non-thinking mode for short-answer families, and report which.
- Only 10% of answers used the requested tags: keep the `\boxed{}` fallback, and add a small format reward or a one-shot example.

## Phase 4: Comparison and ablations

The central comparisons hold model, data and compute fixed and change only the training signal; every claimed gain must survive its matching control.

**Encoder regime: the four arms**

| Arm | Init | Extra training | Isolates |
| --- | --- | --- | --- |
| UniXcoder | unixcoder-base-nine | None | Starting point |
| UniXcoder + MLM | Same | MLM only on Fixpoint’s C corpus, same steps | Effect of seeing more C code |
| TRACED | Same | Execution-trace objectives (released checkpoint) | Execution signal |
| Fixpoint-UniXcoder | Same | MLM + static-fact objectives, same steps | Static signal |

The claim “static facts help” needs Fixpoint > UniXcoder + MLM. The claim “static facts are competitive with execution” needs Fixpoint ≥ TRACED. TRACED was pretrained on different code, so add, if time allows, a fifth arm: TRACED’s objectives on our corpus with traces from CodeNet inputs.

**TRACED + Fixpoint arm (E25).** Start from TRACED’s released checkpoint and continue pretraining with Fixpoint’s objectives for the Fixpoint-UniXcoder budget. Its control continues the same checkpoint with MLM on the same C code for the same steps. Both, and TRACED as released, are fine-tuned with TRACED’s scripts on every TRACED task, execution estimation included. The claim “static facts add to execution” needs TRACED + Fixpoint > TRACED + MLM; execution estimation shows whether TRACED keeps its execution skills.

**PDBERT-style arm.** Same initialization and budget, trained only on our dependency facts (From/Inout) as control- and data-dependence objectives. Fixpoint must beat it to show that value ranges, reachability and proofs add something beyond dependencies, the closest prior static signal with positive transfer.

**LLM regime: the arms**

| Arm | Training | Isolates |
| --- | --- | --- |
| Base | None | Starting point |
| Format control | SFT/RL on the same tasks with shuffled answers, same steps | Gains from format, prompting or extra steps alone |
| Execution control | Same recipe on execution-derived tasks (CodeI/O-style input/output prediction on the same C programs where runnable), same compute | Static versus execution signal |
| Fixpoint SFT | Mid-training and/or SFT on facts | Supervised imitation |
| Fixpoint RL | RL on facts | Verifiable-reward training |
| Fixpoint SFT + RL | Both | Full recipe |

Where a published method released a checkpoint on the same base, that checkpoint is one more arm, evaluated through our harness: CodeI/O’s released models on Qwen2.5-Coder-7B, LLaMA-3.1-8B and DeepSeek-Coder-V2-Lite, and SemCoder on DeepSeek-Coder-6.7B-base. Each of these comparisons reports the base model’s published score, our reproduction, the published method’s checkpoint, Fixpoint, and the matched controls.

**Published checkpoints + Fixpoint (E25).** Each released checkpoint above (SemCoder and CodeI/O; any further checkpoint is named in E25’s pre-registration before it runs) also gets the Fixpoint recipe on top, at the compute of the Fixpoint arm on that base. Its control continues the same checkpoint with format-control training for the same compute. Each is evaluated on every benchmark the method’s own paper reports, through our harness and reproduced first (fairness rule 2), plus our LLM evaluations. The claim “Fixpoint adds to method X” needs X + Fixpoint > X + format control, with a confidence interval excluding zero, on that method’s own benchmarks.

On Qwen2.5-Coder-7B, [ExecVerify](https://arxiv.org/html/2603.11226v1) (RL with rewards checked against interpreter traces) is the strongest recent execution-RL method. Its reported numbers are reproduced first, and its recipe rerun at our compute budget serves as the execution control for Fixpoint RL.

**Ablations (run on the cheaper configuration first: encoder, or Qwen3-1.7B)**

- Leave one fact family out at a time, to find which facts carry the transfer.
- `certain`-only facts versus all facts.
- Eva precision level (cheap and coarse versus expensive and precise analyses).
- Data scale: 10%, 30%, 100% of the corpus.
- Single analyzer (Eva only) versus Eva + WP + MOPSA.
- Python facts through MOPSA (it supports a large subset of Python 3) are left to a follow-up paper; this paper measures C-to-Python transfer as is.

**Combined arm (E14).** Static facts plus execution in one model, same total compute as each single-signal arm. Encoder: TRACED’s objectives and ours on the same corpus. LLM: a 50/50 mixture of static-fact tasks and execution tasks, fixed in advance, with one sensitivity variant (75/25).

**More ablations (E20)**

- Training format: token classification, question/answer, and annotated-code mid-training.
- Rationales: answers only versus short reasoning before the answer.
- Reward shaping: graded scores (IoU, F1) versus exact match only.
- Answer distribution: balanced versus natural.
- Context: the function alone versus the whole file.
- Answer granularity: coarse categories (sign, zero, unbounded) versus exact intervals.
- Order: static then execution versus mixed, for the combined arm.

## Behavior and robustness analyses

These studies ask how the trained models behave, not only how well they score. Static analysis gives them a rare advantage: the analyzer can be re-run on any modified program, so every variant gets sound ground truth for free.

**Robustness to code changes (E17, RQ5)**

- **Meaning-preserving edits, where the answer must not change:** renaming identifiers (including misleading names such as calling an unchecked index `safe_idx`), inserting dead code, reordering independent statements, rewriting loops (for and while), rewriting expressions (commutativity, De Morgan), inlining macros, adding misleading comments, extracting or inlining functions.
- **Meaning-changing minimal edits, where the answer should change:** off-by-one bounds, flipped comparisons, a removed bounds check, a changed constant, swapped arguments.
- **Familiar-pattern traps:** code that looks like a well-known safe idiom but hides a small bug, the abstraction bias shown to mislead LLM code analysis ([NDSS 2026](https://www.ndss-symposium.org/wp-content/uploads/2026-f2066-paper.pdf)).
- Metrics: invariance rate on meaning-preserving edits, sensitivity rate on meaning-changing edits (the prediction changes when the analyzer’s answer changes), and the accuracy drop on traps.
- Applied to static-facts questions, vulnerability detection samples (PrimeVul, Devign) and, with execution-checked labels, CRUXEval.

**Semantics or analyzer artifacts (E16, RQ4)**

On CodeNet programs with test inputs, extended by fuzzing, each fact is labeled confirmed by execution, proved by the analyzer, or possible but never observed (a likely false alarm). The key measure is how often the model sides with the analyzer against observed behavior in that last group, compared across training on all facts, `certain`-only facts and different precision levels.

**What the model represents (E15, RQ3)**

Freeze each model and train linear probes on hidden states at variable occurrences, layer by layer, to decode value-range category, reachability and branch feasibility. Control tasks with shuffled labels measure probe selectivity, so a good probe score reflects the model and not the probe. Labels come from both the analyzer and executions.

**Consistency and calibration (E19, RQ7)**

- Logical constraints across related questions on the same program: an unreachable line has dead checks and infeasible branches; a branch that can only be true makes its else part unreachable; a value range must agree with the branch answers that test it. Report the share of program-level question sets answered consistently, next to REval’s incremental consistency score.
- Calibration: expected calibration error from answer probabilities, accuracy versus coverage when the model may abstain, and whether it says “unknown” on facts the analyzer could not prove.

**Generalization slices (E18, RQ6)**

Evaluation results broken down by function length, call-chain depth to the fact, loop nesting, pointer use and project domain, plus language transfer (CRUXEval-X C++ and Python CRUXEval).

**Agent behavior on real tasks (E21, RQ9)**

On SWE-bench trajectories with the same scaffold: fault localization (files and lines edited against the gold patch), number of test runs, steps to the first correct edit, and how often the agent reasons explicitly about reachability or value ranges.

## Downstream fine-tuning study

This study asks the most practical question: if you fine-tune an open LLM on a widely used task, does starting from a Fixpoint-trained version of that LLM give a better result? It extends TRACED’s encoder protocol (pretrain, then fine-tune per task) to decoder LLMs, with every factor except the intermediate training held fixed.

**Design: two stages, one variable**

1. **Stage A, intermediate training (the only thing that varies).** Arms: none; continued pretraining on the same C corpus without facts (controls for extra code); format control with shuffled answers; execution control on the same programs (CodeNet runs); Fixpoint; Fixpoint plus execution. All arms with the same token budget.
2. **Stage B, task fine-tuning (identical for every arm).** Same train split, prompt and label format, method (LoRA with fixed rank, or full fine-tuning, decided once; starting point: The Semantic Trap’s published setup, LoRA rank 8, alpha 32, 3 epochs), epochs, class balancing, and the same small learning-rate grid per arm, selected on the validation split. Decision thresholds are also set on validation.
3. **Evaluation.** Each benchmark’s official test split and metrics, 3 Stage B seeds per arm, paired statistical tests over test items (McNemar for classification, paired bootstrap for F1).

**Tasks (each has an official train split)**

| Task | Benchmark | Primary metric | Why |
| --- | --- | --- | --- |
| Vulnerability detection, realistic | [PrimeVul](https://arxiv.org/abs/2403.18624) (chronological split, paired functions) | Pairwise accuracy, VD-S, F1 | The credible one: a 7B model that scored 68.26% F1 on BigVul reached only 3.09% F1 on PrimeVul in its paper |
| Vulnerability detection, classic | CodeXGLUE Devign, ReVeal, D2A | Accuracy or F1 as in TRACED | Comparability with TRACED and most prior work |
| Vulnerable versus patched pairs | PrimeVul pairs, plus the protocol of [The Semantic Trap (2026)](https://arxiv.org/html/2601.22655v1) | Pair accuracy, robustness drop | Fine-tuned LLMs struggle to tell vulnerable code from its patch; static facts should help exactly here |
| Clone detection | POJ-104 | MAP@R | Semantic equivalence, also a TRACED task |

BigVul is reported only if needed for comparison with older numbers, flagged as noisy.

**Models (open base checkpoints)**

| Model | Why |
| --- | --- |
| Qwen2.5-Coder-7B | CodeI/O base: same-base comparison with its released checkpoint |
| LLaMA-3.1-8B | CodeI/O base, second family |
| DeepSeek-Coder-V2-Lite | CodeI/O base, mixture-of-experts architecture |
| SemCoder’s 6.7B base | Same-base comparison with SemCoder |
| A Mistral model with open base weights (for example a small Mistral 3 model, or Devstral Small 2 at 24B if compute allows) | Third family; Devstral Small 2 is Apache 2.0 |
| Qwen3-1.7B | Development and ablations |

**Reproduce before comparing.** For each task, the “none” arm must first match published fine-tuning results for that model or a model of its size (for example the PrimeVul paper’s fine-tuned 7B results), within tolerance. Only then are the other arms run.

**Isolation checklist, signed off per run in the decision log**

- Same base checkpoint and tokenizer for every arm.
- Same Stage A token budget; Stage A corpus decontaminated against the task’s test projects and near-duplicates.
- Identical Stage B code, data, prompt, hyperparameter grid, epochs, seeds and selection rule.
- Same precision (bf16) and inference settings; no quantization differences between arms.
- GPU hours reported per arm.

**Extra questions this study answers**

- **Data efficiency:** Stage B with 1%, 10% and 100% of the training data. Intermediate training usually helps most when task data is scarce; we test whether that holds here.
- **Robustness after fine-tuning:** the E17 transformation suite and the vulnerable-versus-patched pairs on every fine-tuned model.
- **What fine-tuning keeps:** probes (E15) before and after Stage B, to see whether task fine-tuning preserves or overwrites the semantic knowledge from Stage A.

## Experiment matrix

Each experiment answers one question against a named control; core experiments (E0 to E9, E14, E16, E17, E22 to E24 for one model, and E25 on TRACED and one released LLM checkpoint) run first, the rest belong to the extensions.

| ID | Question | Compares | Primary metric |
| --- | --- | --- | --- |
| E0 | Does our harness reproduce published numbers? | Phase 1 work items | Within tolerance |
| E1 | Are our facts sound and how precise? | Eva ranges versus observed values on executed CodeNet programs | Violation count (must be 0), range width ratio |
| E2 | Do static facts help an encoder? | Fixpoint-UniXcoder versus UniXcoder + MLM versus UniXcoder | POJ-104 MAP@R, Devign Acc, ReVeal F1, D2A Acc, PrimeVul |
| E3 | Are static facts competitive with execution? | Fixpoint-UniXcoder versus TRACED | Same, plus execution estimation (path and value exact match) |
| E4 | Which facts transfer? | Leave-one-family-out | Drop per task |
| E5 | Do proofs matter more than possibilities? | `certain`-only versus all facts | Same |
| E6 | Does analyzer precision matter? | Precision levels | Same |
| E7 | Does RL on facts improve an LLM? | Base, format control, Fixpoint RL | CRUXEval-O/I, REval, CRUXEval-X C++, static-facts eval |
| E8 | SFT, RL or both? | Fixpoint SFT, RL, SFT + RL | Same as E7 |
| E9 | Static or execution signal for LLMs? | Fixpoint versus execution control, same compute | Same as E7 |
| E10 | No regressions? | All LLM arms | EvalPlus, LiveCodeBench code generation |
| E11 | Does it reach real tasks? | Best Fixpoint LLM versus base, same scaffold | SWE-bench Verified resolved rate, PrimeVul (LLM setting) |
| E12 | How does it scale? | 10/30/100% data, 1.7B versus 4B | E7 metrics |
| E13 | Is any gain contamination? | Decontaminated versus raw corpus; benchmark items dated after base-model cutoff | Score difference |
| E14 | Do static and execution signals complement each other? | Combined arm versus each single-signal arm, same compute | Scores per pre-registered task class |
| E15 | What do hidden states encode? | Layer-wise linear probes, all arms, with control tasks | Probe accuracy and selectivity |
| E16 | Semantics or analyzer artifacts? | All facts versus certain-only versus precision levels, on likely false alarms | Share of predictions siding with the analyzer against observed behavior |
| E17 | Is it robust to code changes? | All arms on the transformation suite and familiar-pattern traps | Invariance rate, sensitivity rate, trap accuracy drop |
| E18 | How far does it generalize? | Results sliced by length, call depth, loops, pointers, domain, language | Score per slice |
| E19 | Consistent and calibrated? | All arms on program-level question sets | Consistency rate, REval IC score, ECE, accuracy versus coverage |
| E20 | Which training format works best? | Format, rationales, reward shaping, balance, context, granularity, order | E2 and E7 metrics |
| E21 | Do agents behave differently? | Best Fixpoint LLM versus base on SWE-bench trajectories | Localization accuracy, test runs, steps to first correct edit |
| E22 | Does Fixpoint training improve task fine-tuning? | Same LLM, six Stage A arms, identical Stage B on PrimeVul, Devign, ReVeal, D2A, POJ-104 | Each benchmark’s official metric; McNemar and paired bootstrap |
| E23 | Does it help more when task data is scarce? | E22 with 1%, 10%, 100% of each train split | Gain over the none arm per data fraction |
| E24 | Are fine-tuned models more robust, and does fine-tuning keep the semantics? | Vulnerable-versus-patched pairs, E17 suite and E15 probes before and after Stage B | Pair accuracy, invariance and sensitivity rates, probe accuracy |
| E25 | Does Fixpoint add to existing methods? | Each released execution-trained checkpoint (TRACED; SemCoder; CodeI/O) + Fixpoint versus the same checkpoint + matched control (MLM or format control) versus the checkpoint as released, same compute | Every benchmark the method’s own paper reports, plus the E2 or E7 metrics |

## Evaluation rules

These rules apply to every reported number; a result that breaks one is rerun, not footnoted.

1. **Official settings.** Each benchmark runs with its authors’ code, prompts, sampling settings and scorer, at the pinned versions frozen at the end of Phase 1. Deviations are listed in code-bench’s README.
2. **Seeds and statistics.** Encoder fine-tuning: at least 3 seeds per arm and task, mean and standard deviation. LLM sampling benchmarks: the benchmark’s own sample count (for example n=10 on CRUXEval). Compare arms with paired bootstrap confidence intervals over benchmark items; apply Holm correction across the comparisons in one table.
3. **Same budget per comparison.** Arms in one comparison share initialization, steps, batch size, sequence length and decoding settings. Report GPU hours per arm.
4. **Decontamination.** Training corpus filtered against every evaluation set (Phase 2). For LLMs, also report results on benchmark items released after the base model’s training cutoff where available (LiveCodeBench date filter).
5. **No tuning on test.** Hyperparameters and checkpoints are chosen on validation splits or on the static-facts eval split, never on benchmark test sets.
6. **Majority baselines.** Every classification-like score (static-facts families, vulnerability detection) is shown next to the always-majority score.
7. **Same scaffold for agents.** SWE-bench runs use the same mini-swe-agent configuration and step limit for every model.
8. **Everything logged.** Config, code commit, data version, analyzer versions, seed and hardware stored with each result; failed and abandoned runs logged too.

## Compute and infrastructure

The existing stack is kept: Apptainer images on a Slurm cluster, code-bench environments, prime-rl for RL. Development runs on a local 8 GB GPU, and larger cluster GPUs are available on demand. A workload moves to the cluster only when 8 GB cannot run it with the paper’s settings.

| Workload | Resources | Notes |
| --- | --- | --- |
| Fact extraction | CPU array jobs, analyzer image | Per-target timeout (currently 1 h); scale by adding targets, not time |
| Encoder pretraining (125M) | A few GPUs for days, not weeks | Matches TRACED’s budget; read TRACED’s paper for its exact steps and hardware before fixing ours |
| Encoder fine-tuning | 1 GPU per run, about 3 to 7 h per vulnerability run locally | 5 tasks × 4 arms × 3 seeds = 60 runs, plus ablations |
| LLM SFT and RL | prime-rl needs at least 2 GPUs (vLLM plus trainer); 1.7B and 4B. On the free tiers: `scripts/llm/grpo_pilot.py` (TRL GRPO, vLLM in the same process) on one A100 | Smoke run first (`training/smoke.toml`); the one-GPU pilot is smoke-run on CPU |
| LLM evaluation | vLLM serving, 1 GPU per model for 1.7B and 4B | CRUXEval, REval, EvalPlus, LiveCodeBench are hours; SWE-bench is the expensive one |
| SWE-bench | Docker for the official harness, or Singularity/Modal per code-bench README | Plan for 500 instances per arm only for the final comparisons |

**Fits on the local 8 GB GPU:** Devign, ReVeal and D2A fine-tuning (already run there), encoder ablation fine-tunes, Qwen3-1.7B evaluation through vLLM (CRUXEval, EvalPlus, LiveCodeBench, REval, static-facts), smoke tests. Fact extraction is CPU-only.

**Needs the cluster:** POJ-104 at the paper’s batch size; Fixpoint-UniXcoder and UniXcoder + MLM pretraining at TRACED’s budget (locally only with a much smaller batch and gradient accumulation, too slow for the real runs); every SFT and RL run (prime-rl needs at least 2 GPUs); Qwen3-4B serving in 16-bit (its weights alone are about 8 GB); SWE-bench at full scale; 7 to 8B fine-tuning in the downstream study (on 8 GB it would need 4-bit quantization, which changes the setup, so it is not used for reported numbers).

The training image (`containers/train.def`, about 20 GB) is built on a GPU node first; it is the blocker for every training row.

## Milestones and order of work

The encoder regime comes first: it is cheap, directly comparable with TRACED, and answers the core question before the expensive LLM work. M0 to M5 deliver the core paper (including the combined arm, the analyzer-artifact test and the robustness suite); M6 and later are extensions.

1. **M0, cluster bring-up.** Build both images on the cluster; run the RL smoke (`training/smoke.toml`). Gate: one real RL step completes; analyzer image extracts the clamp fixture.
2. **M1, reproduction (Phase 1).** POJ-104, 3 seeds on all TRACED tasks, CodeBERT and GraphCodeBERT, PrimeVul, LLM leaderboard checks, SemCoder check. Gate: Phase 1 exit gate; harness frozen.
3. **M2, data at scale (Phase 2).** CodeNet C and library extraction, decontamination, balancing, soundness spot check (E1). Gate: Phase 2 exit gate.
4. **M3, encoder study.** Pretrain Fixpoint-UniXcoder and UniXcoder + MLM; run E2 and E3. **Decision point:** if Fixpoint does not beat UniXcoder + MLM, run E4 to E6 to find out why before any LLM work, and consider pivoting the paper to the analysis of why static facts do not transfer.
5. **M4, encoder ablations, combined arm and behavior studies (E14, E16, E17 on the encoder).** E4 to E6, and TRACED + Fixpoint (E25).
6. **M5, LLM study.** Ablations on Qwen3-1.7B with balanced tasks (E7 to E10), then the same-base comparisons with the released CodeI/O and SemCoder checkpoints at 7 to 8B, and Fixpoint on top of them (E25). Gate: Fixpoint beats the format control on CRUXEval or REval with a confidence interval excluding zero. **On the free tiers (owner's decision, 2026-12-29, `docs/decisions/2026-12-29-llm-compute.md`):** M5 is reduced to the K4-llm pilot on one Colab A100 (its Amendment 1) and, if it shows a signal, one registered Qwen3-1.7B comparison of Fixpoint RL against the format control, reported as a pilot. The 7 to 8B same-base pairs and E25's LLM part need compute the project does not have.
7. **M6, scale and real tasks.** E12 at 4B, then E11 (SWE-bench, PrimeVul) on the best arm, and E13.
8. **M7, write-up.** Paper with all arms, controls, negative results and the released data card.

## Risks and open questions

The largest scientific risk is that facts the model can learn do not transfer; the plan’s controls are there to show that clearly either way.

| Risk | Guardrail |
| --- | --- |
| No transfer, as found for syntactic analysis tasks | UniXcoder + MLM and format controls; leave-one-family-out to locate any effect; a clean negative result is still a contribution |
| Gains come from extra C code, not from facts | UniXcoder + MLM arm with the same corpus and steps |
| Model learns analyzer imprecision (over-approximated ranges) | Precision tracking, `certain`-only ablation, range width measured against executions |
| Unsound facts from configuration bugs | Soundness spot check on executed programs (E1) |
| Constant-answer shortcut | Balanced families, majority baselines reported |
| C training does not transfer to Python benchmarks | CRUXEval-X C++ and REval alongside CRUXEval; optional MOPSA Python facts |
| Noisy vulnerability benchmarks (Devign, ReVeal) | Add PrimeVul; never lead with D2A, whose labels come from static analysis |
| TRACED’s execution-estimation data unavailable | Regenerate with our TRACED-compatible collector (K2); if TRACED’s checkpoint misses its published numbers, report both and explain, stated openly |
| Benchmark contamination | Decontamination filter, post-cutoff LiveCodeBench items, E13 |
| Compute runs out | Encoder study first; LLM study at 1.7B before 4B |

**Decisions taken (Dec 18, 2026)**

- Hardware: local 8 GB GPU for development; cluster GPUs on demand for the workloads listed under Compute.
- Venue: an SE conference (ICSE, FSE or ASE), no fixed deadline; completeness over speed.
- Order: encoder regime first; LLM regime after the M3 decision point.
- Data: as much public code as the scaling study needs; benchmark train splits only for their own fine-tuning step; benchmark test data never in training (fairness rule 5).
- Base LLMs: Qwen3-1.7B for development, then same-base pairs with CodeI/O and SemCoder at 7 to 8B. LiveCodeBench’s Qwen prompt gets a documented patch; the LLaMA and DeepSeek bases do not need it.
- Python facts through MOPSA: a follow-up paper, not this one.
- TRACED data: we do not contact the authors. ReVeal is reported with our carved validation split and a full-train variant; execution estimation is regenerated with our TRACED-compatible tracer and always reported, with TRACED’s published numbers next to ours.

**Still open**

- Confirm SemCoder’s exact base model and training budget from its repository before fixing that same-base arm.
- Confirm TRACED’s pretraining corpus size and steps from its paper and release, which set the matched budget for the head-to-head.

## References

**Baselines and related training approaches**

- [TRACED: Execution-aware Pre-training for Source Code (ICSE 2024)](https://arxiv.org/abs/2306.07487)
- [SemCoder: Training Code Language Models with Comprehensive Semantics Reasoning (NeurIPS 2024)](https://arxiv.org/abs/2406.01006)
- [CodeI/O: Condensing Reasoning Patterns via Code Input-Output Prediction (ICML 2025)](https://arxiv.org/abs/2502.07316)
- [CWM: An Open-Weights LLM for Research on Code Generation with World Models (Meta, 2025)](https://arxiv.org/abs/2510.02387)
- [Do Code LLMs Do Static Analysis? (2025)](https://arxiv.org/html/2505.12118)

**Added from the literature review**

- [PDBERT: pre-training with program dependence prediction (ICSE 2024)](https://arxiv.org/abs/2402.00657)
- [CODE-MVP: multi-view contrastive pre-training (2022)](https://arxiv.org/abs/2205.02029)
- [ProGraML: graph representations for program analysis (ICML 2021)](https://arxiv.org/abs/2003.10536)
- [ExecVerify: RL with execution-verified rewards (2026)](https://arxiv.org/html/2603.11226v1)
- [TracePile: execution-trace continued pretraining (2025)](https://arxiv.org/html/2510.23629v1)
- [The Semantic Trap: fine-tuned LLMs and vulnerability root causes (2026)](https://arxiv.org/abs/2601.22655)
- [SV-TrustEval-C (2025)](https://arxiv.org/html/2505.20630v1)
- [CoRe: static-analysis reasoning benchmark (NeurIPS 2025)](https://neurips.cc/virtual/2025/poster/121601)

**Benchmarks**

- [Vulnerability Detection with Code Language Models: How Far Are We? (PrimeVul, ICSE 2025)](https://arxiv.org/abs/2403.18624)
- [CRUXEval-X: multilingual code reasoning (ACL 2025)](https://arxiv.org/abs/2408.13001)
- [Reasoning Runtime Behavior of a Program with LLM: How Far Are We? (REval, ICSE 2025)](https://arxiv.org/abs/2403.16437)

**Analyzers**

- [MOPSA: Modular Open Platform for Static Analysis (C and Python)](https://mopsa.lip6.fr/)

**Project sources**

- [fixpoint repository](https://github.com/Maykelmattar/fixpoint): `README.md`, `REPORT.md`, `HANDOFF.md`, `code-bench/README.md`

**Standard background (not re-checked here):** CodeXGLUE (Lu et al., 2021); UniXcoder (Guo et al., 2022); GraphCodeBERT (Guo et al., 2021); CRUXEval (Gu et al., 2024); EvalPlus (Liu et al., 2023); LiveCodeBench (Jain et al., 2024); SWE-bench (Jimenez et al., 2024); Project CodeNet (Puri et al., 2021); D2A (Zheng et al., 2021); Frama-C Eva and WP documentation.
