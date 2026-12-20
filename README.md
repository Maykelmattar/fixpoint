# Fixpoint

Static facts about C code, turned into training tasks for code models. Every answer comes from a static analyzer, so no program is ever run and no test inputs are needed. Because the analyzers are sound, "this never happens" answers are proofs.

```
C project ──► Frama-C (Eva, RTE, WP, From, Inout) ──► facts.jsonl ──► tasks.jsonl ──► verifiers taskset ──► prime-rl
             fixpoint extract                                         fixpoint tasks   static-facts         training/
```

Trained checkpoints are exported to Hugging Face format and benchmarked with [code-bench](code-bench/), which runs TRACED/CodeXGLUE, CRUXEval, EvalPlus, LiveCodeBench and SWE-bench the way their authors do.

## Layout

```
frama_c/                    OCaml Frama-C plugin: dumps Eva/From/Inout results as JSON lines
src/fixpoint/               CLI: extract (run analyses), tasks (facts -> tasks), import-oscs (targets)
targets/                    analysis targets (sources, machdep, entry point, Eva flags)
environments/static_facts/  verifiers taskset over tasks.jsonl
training/                   prime-rl configs (rl.toml, smoke.toml)
containers/                 Apptainer/Singularity images: analyzers.def (CPU), train.def (GPU)
scripts/                    sbatch scripts for the cluster, checkpoint export
third_party/prime-rl/       prime-rl, pinned (submodule)
tests/                      unit tests + an end-to-end extraction on tests/fixtures/clamp.c
```

## Facts

`fixpoint extract targets/2048.yaml` runs two Frama-C sessions:

1. **Eva session.** RTE turns every potential runtime error into an assertion. Eva analyses from the entry point, then the plugin dumps per-statement facts, and Report records the status of every assertion.
2. **WP session.** The same RTE assertions are proved with WP (Alt-Ergo, Z3) function by function, with no calling context.

| kind | from | what it says |
|---|---|---|
| `value` | Eva | values a scalar lvalue can hold before (and after, when written) a statement |
| `address` | Eva | variables a memory access (`*p`, `t[i]`, `p->f`) can touch |
| `condition` | Eva | whether an `if` condition can be true / can be false |
| `statement` | Eva | reachability, kind, CIL text |
| `loop` | Eva | iterations, unrolling and widenings at the loop head |
| `function` | Eva | whether it is called, and by whom |
| `dependencies` | From, Inout | which inputs each output may depend on; external inputs/outputs |
| `property` | Eva / WP via Report | status of each RTE assertion and annotation: valid, unknown, dead… |
| `loop_bound` | Loop plugin | estimated maximum iterations of each loop |
| `nonterm` | Nonterm | a loop or call no execution leaves, or a return no execution reaches |
| `check` | MOPSA (`--tools …,mopsa`) | MOPSA's verdict on each overflow, memory access, division, shift, pointer comparison |

Facts hold for all executions from the entry point, because Eva over-approximates. Statuses distinguish what is proved (valid, dead) from what could not be proved (unknown).

`--tools eva,wp,mopsa` also runs [MOPSA](https://mopsa.lip6.fr), a second sound abstract interpreter (`MOPSA=path/to/mopsa-c`). Its `check` facts give a verdict (safe, warning, error) for every overflow, memory access, division, shift and pointer comparison. A runtime check counts as proved when Eva or MOPSA proves it, and `runtime_error` tasks record which in `proved_by`. 32-bit targets need the system's 32-bit C headers (`libc6-dev-i386`). The analyzer image has both MOPSA 1.2 and those headers.

## Tasks

`fixpoint tasks out/*/facts.jsonl --out tasks/tasks.jsonl` writes question/answer pairs. Each shows the code with line numbers (the whole file up to `--max-lines`, else the function) and asks for an answer in `<answer></answer>` tags:

| family | question | answer, scoring |
|---|---|---|
| `value_range` | values of `x` just before line L | `[min, max]`, IoU with Eva's range |
| `branch` | can the condition at line L be true / false | two booleans, fraction right |
| `reachability` | can line L ever execute | yes/no |
| `runtime_error` | can this check (overflow, bounds, …) fail on some execution | yes/no, from Eva |
| `local_safety` | does the check hold for every caller of the function | yes/no, from WP |
| `dependencies` | which variables can the result of `f` depend on | names, F1 |
| `pointer_targets` | which variables can this access touch | names, F1 |
| `loop_bound` | at most how many iterations can the loop at line L run | integer, 1 − relative error |

`certain` marks answers that follow from soundness alone: proved-safe checks, impossible branches, dead code. The `static-facts` taskset can keep only those (`--env.taskset.certain_only true`) or filter by family.

## Running locally

```bash
uv sync                                                      # fixpoint + verifiers + static-facts
export FRAMAC=$HOME/.opam/4.14.1/bin/frama-c                 # Frama-C whose libraries build the plugin
uv run fixpoint extract targets/2048.yaml                    # -> out/2048/facts.jsonl
export OSCS=/path/to/open-source-case-studies              # targets/oscs/*.yaml name sources as ${OSCS}/...
uv run fixpoint extract targets/oscs/khash__khash.yaml
uv run fixpoint import-oscs $OSCS/{jsmn,kilo,semver}         # new specs (absolute paths) -> targets/oscs/*.yaml
uv run fixpoint tasks out/2048/facts.jsonl --out tasks/tasks.jsonl
uv run vf-validate static-facts --runtime.type subprocess -n 250                    # gold answers score 1.0
uv run pytest                                                # unit + end-to-end tests
```

To evaluate a model on the tasks, point `vf-eval` at a vLLM server (for example `code-bench/benchmarks/llm/serve.sh Qwen/Qwen3-1.7B`):

```bash
LOCAL_API_KEY=EMPTY uv run vf-eval static-facts -m Qwen/Qwen3-1.7B --env.agent.harness.id null \
  --env.agent.runtime.type subprocess --client.base-url http://localhost:8000/v1 \
  --client.api-key-var LOCAL_API_KEY -n 100 --no-push
```

`uv run python scripts/eval_summary.py outputs/<run>/traces.jsonl` prints the reward per family, next to what always giving the family's most common answer would score.

## On the cluster (Apptainer/Singularity)

Start with the [M0 and K4 runbook](docs/cluster.md) for image builds, the clamp and two-GPU
smoke checks, pilot data preparation and matched runs. For running M1 reproductions on a
rented SSH GPU machine without Slurm, see the [rented GPU runbook](docs/gpu.md). The general
commands below use the default image paths.

```bash
apptainer build containers/analyzers.sif containers/analyzers.def   # Frama-C 32.1 from opam + plugin + CLI
apptainer build containers/train.sif containers/train.def           # prime-rl's image + static-facts

# targets from an open-source-case-studies checkout, mounted at /oscs
apptainer run -B $PWD:/fixpoint -B $OSCS:/oscs containers/analyzers.sif import-oscs /oscs/* --out /fixpoint/targets/oscs
OSCS=$OSCS sbatch --array=0-$(( $(ls targets/oscs/*.yaml | wc -l) - 1 )) scripts/extract.sbatch targets/oscs
# Use a reviewed, decontaminated training manifest as in docs/cluster.md. Never pool all OSCS outputs.

sbatch scripts/train.sbatch training/rl.toml  # full run after preparing tasks/train.jsonl
scripts/export.sh "runs/rl/${RUN_NAME:?set the prime-rl run name}/checkpoints/step_300"
```

Monitoring: prime-rl's file monitor writes `runs/rl/<run-name>/monitors/file/metrics.jsonl`. The local dashboard serves it on port 7788 (`apptainer exec -B $PWD:/fixpoint containers/train.sif /app/.venv/bin/dashboard /fixpoint/runs`); add `--monitors.wandb` for Weights & Biases.

Keep train and eval tasks from different projects (`tasks/train.jsonl`, `tasks/eval.jsonl` in `training/rl.toml`), so evaluation measures transfer to unseen code.

## Status

Checked on this machine:
- **Plugin.** Builds against Frama-C 32.0+dev and, in a clean Ubuntu 24.04 container using `containers/analyzers-setup.sh` (the analyzer image's build steps), against Frama-C 32.1 from opam.
- **Extraction.** Works on 2048, two fixtures with known facts (`tests/test_extract.py`), and 17 open-source-case-studies targets: genann, hiredis, jsmn, kgflags, khash, kilo, libspng, mini-gmp, monocypher, qlz, semver, solitaire, stmr, tweetnacl. The importer only imports the analyses a case study lists in `TARGETS`.
- **Tasks.** `scripts/make_tasks.sh` splits by project, giving 3,060 training tasks and 564 eval tasks (2048, semver, khash held out). Every gold answer scores 1.0 through `vf-validate`. All facts come from one extraction with Eva, WP, the Loop plugin, Nonterm, and MOPSA on the 64-bit targets.
- **Evaluation.** `vf-eval static-facts` runs against vLLM. A first partial run with Qwen3-1.7B showed it answers in `\boxed{}` instead of tags. Scoring now accepts that, and the `answered` metric still tracks tag use. Questions only mention identifiers that appear in the shown code, never CIL temporaries such as `__retres`. Baseline, Qwen3-1.7B (thinking mode, 4,096 output tokens, 100 eval tasks): mean reward 0.456. Per family: reachability 0.86, local_safety 0.63, branch 0.41, runtime_error 0.40, loop_bound 0.34, dependencies 0.26, pointer_targets 0.17, value_range 0.05. 30 episodes ran out of tokens while thinking and scored 0.
- **prime-rl.** Installed, with static-facts inside its environment. `uv run rl @ ../../training/rl.toml @ ../../training/smoke.toml @ ../../training/local.toml --deployment.gpus-per-node 2 --dry-run` resolves every config.

Not done yet:
- A real RL step. prime-rl needs at least 2 GPUs (vLLM plus the trainer), so `training/smoke.toml` runs first on the cluster.
- The training image (`containers/train.def`) has not been built.
- mini-gmp yields few facts: at precision 1, Eva finds an invalid shift early in `mpn_get_str_bits` and stops propagating there, so most of the test is dead. WP aborts on it (unimplemented feature).
- `nonterm` facts are rare (9: kilo, monocypher, qlz). They hold under Eva's assumptions, so a statement after an alarm Eva cannot rule out may show up as non-terminating (qlz `fast_read`). They have no task family yet. Nonterm only proves non-termination, so a "does this loop terminate" question would have no sound "yes" answers.
- Yes/no answers are skewed. In the eval split, 115 of 117 reachability answers are "reachable", 94 of 98 runtime checks cannot fail, and 83 of 92 local-safety checks do not hold for every caller. Training is similar (runtime_error 449 of 489, local_safety 281 of 306; reachability 485 of 660). Always giving the common answer beats the Qwen3-1.7B baseline on every yes/no and branch family, so RL could learn a constant. Balancing answers per family in `fixpoint tasks` (fewer tasks) or weighting rewards is still open.
- `HANDOFF.md` tracks the live plan.
