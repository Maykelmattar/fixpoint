> **Task tracking moved (2026-12-18).** Work is now planned as task specs in `agent-tasks/` and tracked on the dashboard (`make dashboard`; see `docs/agents/WORKFLOW.md` and `AGENTS.md`). This HANDOFF log stays for unattended sessions; its rules below still apply.

# Hand-off: weekend work plan (code-bench + Fixpoint)

Resumable plan for unattended sessions. Each session: read this file, take the lock, do the
next unchecked item(s), update the checkboxes and the log at the bottom, release the lock.

## The goal (from Maykel)

Research idea: train code LLMs with exercises derived from *static* analysis facts (Frama-C Eva,
WP, RTE, From/Inout, …: no execution, sound answers) to improve code understanding, TRACED-style.
Evaluate (a) against TRACED and the CodeXGLUE baselines on TRACED's own benchmarks and (b) on
SWE-bench Verified against SOTA LLMs and the same LLM before/after our training.

- `~/Workspace/code-bench`: benchmarks run *their authors' way* (TRACED scripts + CodeXGLUE
  evaluators, official CRUXEval/EvalPlus/LiveCodeBench harnesses, SWE-bench with mini-swe-agent +
  official harness). Read its README.md.
- `~/Workspace/fixpoint`: our approach. Fact extraction (Frama-C plugin + CLI), task generation,
  verifiers taskset `static-facts`, prime-rl configs, Apptainer images. Read its README.md.
- Prime Intellect's verifiers/prime-rl are for *our approach only*, not for benchmark numbers.
- Final runs happen later on Maykel's cluster with Singularity/Apptainer. Locally we make sure
  everything works.

## Rules

- Never modify `~/ml4eva/benchmarks/oscs-artifact` (Maykel's benchmark checkout); read only.
- Never touch the cluster (factoryai); only write commands/scripts for Maykel.
- No git commit/push unless Maykel asked; leave changes in the working trees.
- GPU (8 GB): run `nvidia-smi` first. If someone else (Ollama, Maykel's Advisor bench) holds it,
  do CPU work instead; never kill their processes.
- Disk: check `df -h ~` before big installs/downloads; keep ≥ 20 GB free. Delete only files you created.
- Frama-C for the plugin: `FRAMAC=$HOME/.opam/4.14.1/bin/frama-c` (32.0+dev, has dev libraries).
- conda envs: `traced` (TRACED scripts), `codebench` (vLLM 0.32 + harnesses). uv projects:
  code-bench/approach, code-bench/benchmarks/swebench, fixpoint (root).
- Put scratch files under fixpoint/runs/ or /tmp; results under each repo's runs/ or out/.

## Lock

`~/Workspace/fixpoint/.handoff.lock` holds the start time of the running session. If it exists and
is less than 4 hours old, another session is working: stop immediately. Otherwise write the
current date into it, and delete it when you finish.

## Plan

### code-bench
- [x] TRACED env + smoke tests (POJ-104 on GPU, D2A on CPU); SWE-bench harness gold check + agent chain.
- [x] D2A reproduction, seed 42: TRACED Acc 60.7 (paper 62.1), UniXcoder 60.4 (paper 61.2).
- [x] vLLM smoke checks: verifiers CRUXEval, official CRUXEval (full 800), EvalPlus HumanEval, mini-swe-agent
  with real tool calls (Qwen3-1.7B). See Log.
- [x] LiveCodeBench smoke (not run yet): `LOCAL=<Qwen2.5-Coder-1.5B-Instruct snapshot dir> NAME=qwen1.5b
  benchmarks/llm/livecodebench.sh Qwen/Qwen2.5-Coder-7B-Instruct codeexecution --n 1` (prompt style of the
  registered 7B, weights of the cached 1.5B). Only when the GPU is free (see TRACED chain below).
- [x] Remaining TRACED reproductions: RUNNING as a detached chain since 2026-10-30 21:36
  (`code-bench/runs/traced-chain.sh`, log `runs/traced-chain.log`, ~3-4 h per run): devign traced,
  devign unixcoder, reveal traced, reveal unixcoder. Don't start GPU work while it runs
  (`pgrep -f traced-chain.sh`). When done, put the four scores into code-bench README's table.
  POJ-104 needs >8 GB at batch 8: cluster only.
- [x] code-bench README: table has D2A; add Devign/ReVeal when the chain finishes, and a short
  "Verified locally" section (CRUXEval 33.7/38.9, EvalPlus 73.2/66.5, SWE-bench gold + agent loop).

### Fixpoint
- [x] Plugin, extract, import-oscs, tasks, static-facts taskset, tests, configs, container defs.
- [x] OSCS batch: ok for genann, jsmn×2, kgflags×2, khash, qlz×2, semver, solitaire, tweetnacl.
- [x] Failed OSCS targets (kilo, libspng, stmr fixed and extracted; importer now handles
  $(shell ... -print-share-path), $(wildcard ...), `-I ..`, include-path headers; WP failures
  no longer drop Eva facts; libc sources from $(FRAMAC_SHARE) are analysed but not mined).
  Still pending: hiredis×5 and mini-gmp reruns (queued, logs out/oscs-hiredis.log,
  out/oscs-minigmp.log), monocypher (Eva > 1 h at precision 1: try -eva-precision 0 in its spec).
  Original notes: hiredis×5 (`$(FRAMAC_SHARE)` sources: fixed in oscs.py/spec.py, re-import
  hiredis and rerun), kilo (WP exit 3: read out/kilo/kilo/wp.log), libspng, mini-gmp, stmr
  (eva.log), monocypher (timeout? raise --timeout or lower precision). Fix the importer/runner,
  not the projects. Rerun: `uv run fixpoint extract targets/oscs/<t>.yaml --jobs 8 --timeout 3600`.
- [x] Retest the analyzer image recipe in Docker (graphviz added to containers/analyzers-setup.sh):
  same docker command as before (copy repo files to /opt/fixpoint, run the setup script, run the
  clamp fixture extraction). Fix until it passes; it checks the plugin builds on Frama-C 32.1.
- [x] Train/eval split by project: `scripts/make_tasks.sh` (eval = 2048, semver, khash). Rerun it
  whenever new targets have facts (hiredis, mini-gmp, monocypher pending).
- [x] Baseline on static-facts with Qwen/Qwen3-1.7B, after the TRACED chain frees the GPU:
  `code-bench/benchmarks/llm/serve.sh Qwen/Qwen3-1.7B` (MAX_LEN=16384 GPU_UTIL=0.85), then from fixpoint
  `vf-eval static-facts ... --env.taskset.tasks_path tasks/eval.jsonl --sampling.max-tokens 4096 -n 100 -c 16`
  (command in README). A first partial run (54 episodes) found two problems, both fixed: Qwen3
  answers in \boxed{} (scoring now falls back to it; metric `answered` still tracks tags) and some
  questions named CIL temporaries (__retres): tasks now only mention identifiers in the shown code.
  Throughput here is ~65 tok/s (GPU power-capped), so 100 tasks take ~1 h. Report reward per family.
- [x] prime-rl locally: installed (third_party/prime-rl/.venv, static-facts + fixpoint installed into it),
  `uv run rl @ ../../training/rl.toml @ ../../training/smoke.toml @ ../../training/local.toml
  --no-monitors.prime --deployment.gpus-per-node 2 --dry-run` resolves all configs. A real RL step
  needs >= 2 GPUs (vLLM + trainer); prime-rl refuses a 1-GPU split, so the first real run is the cluster smoke.
  Original plan: `cd third_party/prime-rl && uv sync --all-extras`,
  install fixpoint + static-facts into its venv (`uv pip install -e ../.. -e ../../environments/static_facts --no-deps`
  as needed), then try `uv run rl @ ../../training/rl.toml @ ../../training/smoke.toml --dry-run`,
  then a real single-GPU attempt with LoRA if it fits 8 GB (Qwen3-0.6B). Paths in rl.toml are
  /fixpoint/...; for local runs use an overlay with local paths (training/local.toml).
  Record what worked; the cluster run is the real one.
- [x] MOPSA as a second analyzer: `--tools eva,wp,mopsa` (MOPSA=~/.opam/frama-c-src/bin/mopsa-c), check facts,
  runtime_error tasks proved by Eva or MOPSA (`proved_by`), test tests/test_mopsa.py. Works on x86_64 targets
  (stmr: 1884 checks); x86_32 targets need libc6-dev-i386 (not installed here; can't sudo). Not in the image yet.
- [x] Loop plugin bounds: `loop_bound` facts (in the Eva session via -loop) and task family (uncertain).
- [x] Re-extract every target with `--tools eva,wp` (RUNNING: runs/reextract-all.sh, started before the
  Nonterm change, so its facts lack `nonterm`; rerun once more, or let the cluster extraction provide them) (plus `mopsa` for x86_64 targets) so all facts include
  loop bounds and the importer/task fixes, then `scripts/make_tasks.sh`. CPU only; ~1-2 h with --jobs 8.
- [x] MOPSA in the analyzer image (opam mopsa.1.2 + libc6-dev-i386): docker test OK, 2048 (x86_32) -> 5307 MOPSA checks.
- [x] Next fact source (optional): Nonterm (facts only, no task family; see Log). Original note: MOPSA (`~/.opam/frama-c-src/bin/mopsa-c`,
  JSON alarms) as a second abstract interpreter; Frama-C Loop plugin bounds; Nonterm.
- [x] Update fixpoint README "Status" with everything verified (update again as items land).

### Last
- [x] Monday report for Maykel: write `~/Workspace/fixpoint/REPORT.md` (short, plain): what was verified and the
  numbers (TRACED reproductions vs paper, LLM harness checks, static-facts baseline per family, facts/tasks
  counts per target), what is not verified and why, and the exact commands to start on the cluster
  (build both images, extraction array job, RL smoke then RL, export, code-bench runs). Refresh it at the end
  of every later session.

## Log
- 2026-10-30: plan written after D2A reproduction finished. Next: vLLM checks (GPU is free).
- 2026-10-30 evening: vLLM checks. Needed VLLM_USE_FLASHINFER_SAMPLER=0 (no nvcc here; now the
  default in benchmarks/llm/*.sh). verifiers CRUXEval-O (20 tasks): pass@1 0.30. Official CRUXEval-O,
  Qwen2.5-Coder-1.5B-Instruct, full 800: pass@1 33.7, pass@5 38.9 (fixed a set -e bug in cruxeval.sh).
  static-facts via vf-eval works (1.5B often omits <answer> tags: 18/60). mini-swe-agent reaches vLLM
  but Qwen2.5-Coder-1.5B writes tool calls as JSON code blocks, so hermes parsing finds none: retry
  with Qwen3-1.7B. Tasks are now shuffled across families. Task split: 2583 train / 858 eval.
  Analyzer image recipe: opam frama-c needs GUI system packages; now OPAMCONFIRMLEVEL=unsafe-yes, retest running.
- 2026-10-30 night: analyzer recipe passes in docker ubuntu:24.04: Frama-C 32.1 from opam, plugin builds,
  clamp fixture -> 89 facts. EvalPlus HumanEval (Qwen2.5-Coder-1.5B-Instruct, greedy): 73.2 base / 66.5 plus
  (leaderboard: 70.7 / 66.5). Qwen3-1.7B through vLLM (hermes parser) makes real tool calls; mini-swe-agent
  ran 6 steps on psf__requests-1142 (LimitsExceeded at the cap, as intended).
- 2026-10-30 ~21:35: prime-rl dry run OK (needs 2 GPUs for real RL). Qwen3-1.7B static-facts partial
  baseline (54 eps): 4/54 used <answer> tags, mean 0.04 -> fixed scoring (\boxed fallback) and task
  quality (no CIL temporaries); tasks regenerated: 2327 train / 543 eval, gold valid_rate 1.0, 24 tests pass.
  Started TRACED chain (Devign, ReVeal x TRACED, UniXcoder) on the GPU for the weekend.

- 2026-10-30 ~21:40: MOPSA integrated (see plan). 25 tests pass. READMEs updated (verified-locally tables, status).
- 2026-10-30 21:47: Loop plugin bounds as loop_bound facts/tasks; 26 tests pass. Analyzer image recipe with
  MOPSA 1.2 + libc6-dev-i386 is being tested in docker (log fixpoint/out/analyzers-docker-mopsa.log).
- 2026-10-30 21:48: queued runs/reextract-all.sh (detached; waits for running extractions, then re-extracts
  all targets with eva,wp,mopsa and rebuilds the task split; log out/reextract-all.log). When it finishes,
  check the log for FAILED targets and tick the re-extract item.
- 2026-10-30 21:56: analyzer image recipe with MOPSA passes in docker (clamp 96 facts, 2048 6690 facts incl. 5307
  MOPSA checks). Lock released; scheduled sessions continue from here.
- 2026-10-30 22:11: first rerun batch done: monocypher ok (20,191 facts, Eva finished within the 1 h timeout), kilo/libspng/stmr ok; its
  hiredis/mini-gmp failures predate the importer fixes (the queued reruns and reextract-all.sh redo them).
- 2026-10-30 22:11: mini-gmp now extracts (345 facts; Eva reaches little: most properties dead, so the analysis likely stops early;
  WP aborts, recorded in summary errors). Worth a look: out/mini-gmp/mini-gmp/eva.log.
- 2026-10-30 22:13: hiredis-format extracts (5,614 facts). The tcp/unix variants list sources as $(TEST_SRCS): importer now
  expands plain makefile variables (test added); specs regenerated, reextract-all.sh picks them up.
- 2026-10-31 00:40: failed OSCS targets done. hiredis tcp/unix (×4) are not analyses of the case study: its makefile
  lists only hiredis-format.eva in TARGETS, and Eva hits the 1 h timeout on them. The importer now imports only
  TARGETS when listed (re-import otherwise identical for all 14 projects; the 4 stale specs deleted). Also fixed a
  regression from the variable expansion: genann's `-ffile-prefix-map=$(mkfile_path)=.` expanded into a
  `$(abspath ...)` make function split into 3 bogus flags; only plain variables are expanded now. mini-gmp extracts
  (345 facts) but Eva hits an invalid shift (mini-gmp.c:1171, `up[i] >> shift`) and stops propagating, so most
  of the test is dead; WP aborts (unimplemented feature). Left as is. 17 OSCS targets now.
- 2026-10-31 00:45: Nonterm as a fact source: `-nonterm` in the Eva session, `nonterm` facts (verdict
  non-terminating/unreachable, statement kind, function from the call stack). Fixture tests/fixtures/spin.c +
  test; 29 tests pass. kilo: 2 facts (main loop at 1271, eva_main's return); 2048: none. No task family: Nonterm
  only proves non-termination, so there are no sound "terminates" answers. Not in the running re-extract
  (started before; stopping it was blocked by the auto-mode classifier, so it was left running).
  GPU still held by the TRACED chain (devign traced at 39% after 2h41, ~7 h per Devign run): LiveCodeBench smoke
  and the static-facts baseline not started.
- 2026-10-31 05:20: reextract-all.sh finished 02:27 (all 18 targets ok; only the 4 deleted hiredis tcp/unix specs
  failed, expected), tasks 564 eval. Its facts have no `nonterm` (process started before the change), so started
  runs/reextract-nonterm.sh (same command; log out/reextract-nonterm.log). Devign TRACED done: Acc 64.6 (paper 65.9),
  in code-bench README; devign unixcoder running since 03:17, then ReVeal x2, so the GPU stays busy. 29 tests pass.
- 2026-10-31 07:50: re-extract item done. runs/reextract-nonterm.sh 05:19-07:42: all 18 targets ok, no failures;
  nonterm facts: kilo 2, monocypher 1, qlz-decompress 4, qlz-stream-decompress 2 (qlz fast_read:117 "non-terminating"
  most likely follows an Eva alarm, i.e. holds only under Eva's assumptions). MOPSA checks only on genann/stmr
  (x86_64; no 32-bit headers here). Tasks: 3060 train / 564 eval, vf-validate valid_rate 1.0 (250), 29 tests pass.
  Devign UniXcoder done: Acc 65.8 (paper 65.3), in code-bench README; ReVeal traced running since 05:44, then
  ReVeal unixcoder. code-bench README already has its "Verified locally" section: that item only waits for ReVeal.
  GPU items (LiveCodeBench smoke, static-facts baseline) still blocked by the chain. REPORT.md refreshed (Last item
  stays open until the baseline/ReVeal land).
- 2026-10-31 11:30: TRACED chain finished 09:10. ReVeal F1: TRACED 45.1 (paper 50.4), UniXcoder 44.1 (paper 47.4); all four
  Devign/ReVeal scores in code-bench README (ReVeal gap noted next to our smaller train split). TRACED item done.
- 2026-10-31 11:30: LiveCodeBench smoke done, but not the planned scenario. codeexecution (and testoutputprediction) crash
  upstream for every Qwen model: no prompt branch for LMStyle.CodeQwenInstruct, falls through to the missing LMStyle.MagiCoder
  (pinned commit = upstream HEAD; harness not patched). Ran codegeneration instead: Qwen2.5-Coder-1.5B weights, 7B's style,
  n=1, --start_date 2025-01-01 (182 problems): pass@1 10.4, same number on a rerun. Fixed on the way: livecodebench.sh used
  `conda run` (ate --n) -> env python; it passed --custom_output_file, an input in lcb_runner, so NAME was ignored and outputs
  went to third_party/LiveCodeBench/output/<repr>/ -> now moved to runs/llm/livecodebench/<NAME>/. codebench env pins added
  to benchmarks/llm/requirements.txt and installed: anthropic==0.125.0 (HUMAN_PROMPT gone in 1.x; vllm needs >=0.71) and
  datasets==3.6.0 (was 5.1.0; dataset scripts gone in 4.x). pip check clean; CRUXEval inference OK after the downgrade
  (50-problem check, output deleted); EvalPlus only import-checked. Open: code execution for Qwen needs a harness patch or another base.
- 2026-10-31 11:30: code-bench README item done (Devign/ReVeal rows, LCB row in "Verified locally", LCB limitations noted).
- 2026-10-31 11:30: static-facts baseline done: Qwen3-1.7B, tasks/eval.jsonl, -n 100, max-tokens 4096, T=0.6 (run dir
  outputs/static-facts--qwen--qwen3-1.7b--null--fb7f4f52, summary out/baseline-qwen3-1.7b-summary.md, new
  scripts/eval_summary.py). Mean reward 0.456; reachability 0.86, local_safety 0.63, branch 0.41, runtime_error 0.40,
  loop_bound 0.34, dependencies 0.26, pointer_targets 0.17, value_range 0.05. 30/100 truncated at 4096 tokens (score 0);
  tags used 10%. Throughput ~370 tok/s aggregate (on AC power), 15 min. PROBLEM: yes/no answers are skewed (eval:
  reachability 115/117 yes, runtime_error 94/98 no, local_safety 83/92 no; train: runtime_error 449/489, local_safety
  281/306) and a constant answer beats the model on all four yes/no/branch families -> needs balancing or reward weighting
  before RL (Maykel's call; not changed). 29 tests pass.
- 2026-10-31 11:30: REPORT.md refreshed (ReVeal, LCB, baseline table, facts/tasks per target, skew warning, LCB limits).
  Every Plan item is now checked; later sessions: only refresh REPORT.md if something changes.
- 2026-10-31 15:19: scheduled session: every Plan item is checked; nothing to do (no changes made).
- 2026-10-31 20:19: scheduled session: every Plan item is checked; nothing to do (no changes made).
- 2026-11-01 00:19: scheduled session: every Plan item is checked; nothing to do (no changes made).
- 2026-11-01 05:19: scheduled session: every Plan item is checked; nothing to do (no changes made).
- 2026-11-01 10:19: scheduled session: every Plan item is checked; nothing to do (no changes made).
- 2026-11-01 15:19: scheduled session: every Plan item is checked; nothing to do (no changes made).
- 2026-11-01 20:19: scheduled session: every Plan item is checked; nothing to do (no changes made).
- 2026-11-02 00:19: scheduled session: every Plan item is checked; nothing to do (no changes made).
- 2026-11-02 05:19: scheduled session: every Plan item is checked; nothing to do (no changes made).
- 2026-11-02 10:19: scheduled session: every Plan item is checked; nothing to do (no changes made).
- 2026-12-23: local tools without sudo: z3 4.13.4 (GitHub release, unzipped under ~/.local/share/fixpoint-tools/z3,
  linked into the fc switch's bin; `why3 config detect` finds it, WP tests pass) and MOPSA 1.2 (LLVM/clang 18 dev
  files from conda-forge in ~/.local/share/fixpoint-tools/env, `opam install mopsa.1.2`, rpath added with patchelf;
  recipe ~/.local/share/fixpoint-tools/build_mopsa.sh). The whole test suite passes locally.
