# M0, K4 pilot and M1 encoder reproductions

These are human-run commands. Use Bash in the repository root on shared storage. Keep
the same checkout and shell throughout. Each `sbatch --wait` prints a job ID and returns
the job's exit status. Stop on failure. Slurm writes combined stdout and stderr under
`runs/`, replacing `%j` with that ID. Keep failed attempts. Archive existing run directories
and use a fresh image directory before repeating a run.

## 1. Configure the site and build both images

Load your site's Slurm and Apptainer modules. The GPU partition must permit unprivileged
Apptainer builds and registry/package downloads. Use a writable build cache with space
for the unpacked CUDA image. Make the public Qwen3-0.6B, Qwen3-1.7B and microsoft/unixcoder-base-nine snapshots available
in the cluster user's Hugging Face cache or allow downloads on the GPU nodes. No Prime
account or API key is needed. The launcher uses local file monitoring.

Replace the site values below. Slurm reads the exported `SBATCH_*` settings on submission.
Use the normal `--export=ALL` environment. Set `CPU_PARTITION` to the GPU partition too
if it accepts CPU-only jobs.

```bash
set -euo pipefail
export SBATCH_ACCOUNT=your_account
export SBATCH_PARTITION=your_gpu_partition
export CPU_PARTITION=your_cpu_partition
export FIXPOINT_IMAGES="$PWD/runs/images"
source scripts/cluster/site.sh
mkdir -p runs
git submodule update --init third_party/prime-rl code-bench/third_party/TRACED_ICSE_24
git rev-parse HEAD | tee runs/revision.txt
git submodule status | tee -a runs/revision.txt
uv sync --frozen --no-default-groups --group dev
export UV_NO_SYNC=1
sbatch --wait scripts/cluster/build_images.sbatch
ls -lh "$FIXPOINT_IMAGES"/{train,analyzers}.sif
```

Expect two nonempty images and their SHA-256 digests in `runs/images-%j.log`.
The build job requests one GPU node. The training definition pins prime-rl
`a566e5d8e`. Check the submodule prefix in `runs/revision.txt` against that tag.

## 2. Extract clamp and verify the analyzer output

```bash
SBATCH_PARTITION="${CPU_PARTITION:?set CPU_PARTITION}" sbatch --wait scripts/cluster/extract_clamp.sbatch
cat runs/m0/clamp/summary.json
uv run python - <<'PY'
import json
from pathlib import Path
root = Path("runs/m0")
def rows(path):
    return [json.loads(line) for line in path.read_text().splitlines()]
facts = rows(root / "clamp/facts.jsonl")
summary = json.loads((root / "clamp/summary.json").read_text())
assert len(facts) == summary["facts"] > 0 and not summary.get("errors"), summary
assert any(f["kind"] == "value" and f["function"] == "clamp_store" and f["line"] == 7
           and f["lval"] == "x" and f["when"] == "before"
           and (f["parsed"]["min"], f["parsed"]["max"]) == (0, 9) for f in facts)
train, held = rows(root / "train.jsonl"), rows(Path("tasks/eval.jsonl"))
assert {t["target"] for t in train} == {"clamp"}
assert not any(t["target"].split("/")[0] == "clamp" for t in held)
assert not {t["prompt"] for t in train}.intersection(t["prompt"] for t in held)
print(len(facts), "clamp facts verified")
PY
```

Expect a positive count and the known index range from `tests/test_extract.py`.
Inspect `runs/clamp-%j.log` and `runs/m0/clamp/{eva,wp}.log` for problems.
Keep the version, spec, image digest and command with the facts. The job also builds
`runs/m0/train.jsonl` and `train.balance.json` from this single authored fixture.
It has no OSCS dependency. Review the fixture's provenance and exclusions before training.
Record the single-source isolation check above in the smoke log.

```bash
{
    echo 'Only tests/fixtures/clamp.c. Excluded every other source. No held-out target or prompt matches.'
    sha256sum tests/fixtures/clamp.c runs/m0/train.jsonl tasks/eval.jsonl
} > runs/m0/decontamination.log
```

## 3. Complete a real RL step

```bash
sbatch --wait scripts/cluster/smoke_rl.sbatch
smoke=runs/rl-smoke/clamp
grep -E 'Step [1-9][0-9]* .*Loss -?[0-9]+\.[0-9]+ .*Throughput [1-9][0-9]* tokens/s' "$smoke/logs/latest/trainer.log"
ls "$smoke/checkpoints/step_3"
```

The two-GPU job runs `scripts/train.sbatch` inside the allocation. It layers
`training/rl.toml`, `training/smoke.toml` and `scripts/cluster/m0.toml` in order.
Expect one inference GPU, one trainer GPU, Qwen3-0.6B, 16 held-out eval items and
three training steps. Inspect `runs/smoke-%j.log`, `$smoke/logs/latest/{trainer,inference,orchestrator}.log`,
`$smoke/configs/latest/resolved/` and `$smoke/monitors/file/metrics.jsonl`.

**M0 passes when both images built, fresh clamp facts passed step 2 and the trainer
logged at least one completed optimizer update with finite loss and real token throughput.**
The trainer emits the step line after `optimizer.step()`. A dry run, startup evaluation
or queued rollout alone cannot pass. All three steps and the final checkpoint indicate
a clean smoke finish. Record any later failure even if step 1 completed.

## 4. Freeze K4 inputs

Start only after human PR approval and commit of both [encoder](preregistration/K4-encoder.md)
and [LLM](preregistration/K4-llm.md) registrations. Use the approved checkout and record
its revision. Supply a reviewed, training-only C corpus with analyzer settings and
versions. Prepare two audit files in `K4_DATA` before checking the groups.

- In `facts.txt`, list one repository-relative `facts.jsonl` path per line in frozen
  order. Keep the project names in the paths. Each file needs its sibling `summary.json`.
- In `decontamination.log`, record project exclusions and normalized-token MinHash
  removals per [Phase 2](PLAN.md#phase-2-static-fact-data-at-scale). Exclude evaluation
  projects, benchmark data and near duplicates. The local path and held-out target
  checks cannot establish near-duplicate clearance.

Both groups use the same files in `configs/k4/`. Replace the comment-only manifest
with the reviewed list. The dashboard flags the missing log until you supply it.
Do not substitute the tracked training sample or a glob over `out/`.

```bash
export K4_DATA=/absolute/path/to/reviewed-inputs
cp "${K4_DATA:?set K4_DATA}"/{facts.txt,decontamination.log} configs/k4/
for group in K4-encoder K4-llm; do
    git log -1 --format='%cs %H' -- "docs/preregistration/$group.md"
    git cat-file -e "HEAD:docs/preregistration/$group.md"
    uv run python scripts/fairness/check_group.py "experiments/$group/group.yaml"
done
uv run python scripts/fairness/check_preregistration.py experiments/
```

Expect `OK K4-encoder` and `OK K4-llm`. Run preparation inside the extraction
image so the CLI can open the absolute source paths recorded in the facts. For
facts referencing `/oscs`, set `OSCS` to the same checkout used by `scripts/extract.sbatch`.
Repeat any other source mounts from extraction at their original container paths.

```bash
mkdir runs/k4
oscs_bind=()
if [[ -n ${OSCS:-} ]]; then oscs_bind=(-B "$OSCS:/oscs:ro" --env OSCS=/oscs); fi
apptainer exec -B "$PWD:/fixpoint" "${oscs_bind[@]}" --pwd /fixpoint "$FIXPOINT_IMAGES/analyzers.sif" \
    /opt/fixpoint/.venv/bin/python -m scripts.cluster.prepare_k4 | tee runs/k4/prepare.log
cat runs/k4/fixpoint.balance.json
wc -l runs/k4/{fixpoint,shuffled}.jsonl tasks/eval.jsonl
sha256sum configs/k4/{facts.txt,decontamination.log} runs/k4/{fixpoint.jsonl,shuffled.jsonl,fixpoint.balance.json} \
    tasks/eval.jsonl > runs/k4/inputs.sha256
```

The helper invokes `fixpoint tasks --balance 0.6` on the checked list with seed 42,
50 tasks per target and family and a 300-line cutoff. Before writing the shuffled
control, it requires at least 40 prompts, 128 retained reachability answers of each
class and a visible source line for every selected encoder example. Verify equal
training row counts and 564 unchanged evaluation rows. Review dropped families.

Commit the frozen `configs/k4/facts.txt` and reviewed `configs/k4/decontamination.log`
together before training and before committing any results. Record that revision.
Keep the facts, generated tasks and all of `runs/` out of Git. Freeze the same model
snapshots, GPU type and input hashes across arms. Keep downstream train data exclusive
to its own fine-tune.

## 5. K4 encoder

Use one compatible GPU and the existing TRACED environment. Run setup once on a
download-enabled host with conda. For a local GPU run the Python and harness commands
directly. On Slurm use the following one-GPU allocation from the submit shell.

```bash
bash code-bench/scripts/setup_envs.sh traced codebench
bash code-bench/scripts/fetch_data.sh traced primevul
PYTHON=$(conda run -n traced which python)
export PYTHON
export SEED=42
unset SMOKE DEVICE
sha256sum --check runs/k4/inputs.sha256
gpu=(srun --partition="$SBATCH_PARTITION" --account="$SBATCH_ACCOUNT" --nodes=1 --ntasks=1 --gres=gpu:1 --cpus-per-task=8 --mem=64G --time=12:00:00)
for arm in mlm fixpoint; do
    "${gpu[@]}" "$PYTHON" experiments/K4-encoder/pretrain.py "$arm" 2>&1 | tee "runs/k4/$arm-pretrain.log"
done
cmp runs/K4-encoder/{mlm,fixpoint}/task_ids.txt
for arm in unixcoder mlm fixpoint; do
    model="$PWD/runs/K4-encoder/$arm"
    if [[ $arm == unixcoder ]]; then model=unixcoder; fi
    "${gpu[@]}" bash code-bench/benchmarks/traced/run.sh reveal "$model" "$PWD/runs/K4-encoder/reveal/$arm"
    cat "runs/K4-encoder/reveal/$arm/score.json"
done
```

Expect 64 loss lines per pretraining arm, matching 256 IDs, checkpoints and tokenizers
under `runs/K4-encoder/{mlm,fixpoint}/`, and three ReVeal `score.json` files with
`log_finetune` alongside. Use fresh copies of the pretraining checkpoints for PrimeVul.

The PrimeVul runner is `code-bench/benchmarks/primevul/run.sh <model> [output_dir]`.
For the K4 pilot, keep `SEED=42` and `PAIRS=100`; the commands below otherwise stay unchanged.

```bash
for arm in unixcoder mlm fixpoint; do
    model="$PWD/runs/K4-encoder/$arm"
    if [[ $arm == unixcoder ]]; then model=microsoft/unixcoder-base-nine; fi
    "${gpu[@]}" env PAIRS=100 bash code-bench/benchmarks/primevul/run.sh "$model" "$PWD/runs/K4-encoder/primevul/$arm"
done
```

## 6. M1 encoder reproductions

For a rented SSH GPU machine without Slurm, use the send/run/fetch kit in [docs/gpu.md](gpu.md).

Run the full Phase 1 encoder matrix on one GPU per array element. Submit from the repository root. It contains 60 TRACED-suite
runs (including the separate full-train ReVeal variant) and 3 PrimeVul runs, for 63 elements.
The ReVeal full-train diagnostic run trains on all 15,867 released train rows for five epochs,
keeps the final checkpoint with no selection, then predicts on test. The paper selected on an
unreleased 2,268-row validation split (TRACED Table 2), so this run does not reproduce TRACED.
It shows the effect of the rows our carved split removes from training; its numbers are never used as results.

```bash
bash code-bench/scripts/setup_envs.sh traced codebench
bash code-bench/scripts/fetch_data.sh traced traced-full primevul
uv run python scripts/cluster/m1_encoders.py --list
sbatch --array=0-62 scripts/cluster/m1_encoders.sbatch
uv run python scripts/power/collect.py --runs runs/m1 --output configs/power_inputs.yaml --reproductions docs/reproductions.yaml
```

The array skips a run when its `score.json` exists. Review the ordered list before submission;
the last three entries are UniXcoder on PrimeVul with seeds 123456, 42 and 43.

## 7. K4 LLM

```bash
for arm in shuffled fixpoint; do
    sha256sum --check runs/k4/inputs.sha256
    sbatch --wait scripts/cluster/k4_rl.sbatch "$arm"
    run="runs/K4-llm/$arm"
    grep 'Step 10 .*Loss' "$run/logs/latest/trainer.log"
    grep 'Evaluated static-facts-eval' "$run/logs/latest/orchestrator.log"
    ls "$run/checkpoints/step_10"
done
```

Expect `runs/k4-rl-%j.log` per job and v0 and v10 reward lines for each arm.
Check the recorded policy versions and complete ID coverage in each run's
`monitors/file/` before comparing. Keep the resolved configs, traces, input hashes,
analyzer versions, hardware, Slurm accounting, GPU hours and all failures. Apply
the registered decision rules to both comparisons. Report null and negative results.
Keep generated files, data and weights out of Git.

## 8. Phase 2 CodeNet extraction

Select the corpus, decontaminate it, then extract Eva facts (configs/p2_codenet.yaml, configs/p2_decontam.yaml).
Outputs stay under `data/` (untracked).

```bash
export CODENET=/path/to/Project_CodeNet            # metadata/, data/, derived/
uv run python scripts/p2/codenet_corpus.py --jobs 16  # -> data/p2/codenet/{manifest.jsonl,specs/,selection.json}
uv run python scripts/p2/traced_exec_split.py --clusters "$CODENET/derived/duplicates/identical_problem_clusters" \
    --out data/p2/traced_exec
uv run python scripts/p2/decontaminate.py --manifest data/p2/codenet/manifest.jsonl --out data/p2/decontam \
    --traced-exec data/p2/traced_exec --clusters "$CODENET/derived/duplicates/identical_problem_clusters" \
    --primevul-dir "$PRIMEVUL_DIR" --jobs 16
# Copy data/p2/decontam/exclude_problems.txt into exclude_problems of configs/p2_codenet.yaml (reviewed, committed).
source ~/.config/fixpoint/framac.env   # local opam Frama-C; inside the analyzer image frama-c is on PATH instead
uv run python scripts/p2/extract_codenet.py --manifest data/p2/decontam/kept.jsonl --jobs 16 [--shard i/N]
```

`extract_codenet.py` skips programs whose `facts.jsonl` and `summary.json` exist, so a rerun resumes and retries
failures (`data/p2/codenet/facts/failed.jsonl`, with the reason; the log keeps rows a later run fixed, so read it
together with the presence of `summary.json`). It refuses specs made from another config (`selection.json`) and
records the hashes of the plugin and of the libc models; if a worker process dies (out of memory) the run
stops and a rerun resumes. `--shard i/N` keeps manifest rows with index
i mod N, for a Slurm array (`--shard $SLURM_ARRAY_TASK_ID/$SLURM_ARRAY_TASK_COUNT`) or several machines.
Programs that use `qsort` or `bsearch` (and do not define them) get analysable models of these functions in their
spec (`library: [$(FIXPOINT_LIBC)/fixpoint_qsort.c]`, see the files' headers), so Eva analyses the comparators instead
of reporting them as never called (Frama-C's libc specifies them in ACSL only); `selection.json` counts them under
`with_callback_stubs`, and drops programs that use them without `<stdlib.h>` (`dropped_callback_without_prototype`:
the implicit declaration conflicts with the model). `facts/extraction.json` records the Frama-C version, tools, timeout and config hash. A run with other settings into
the same root stops.

Measured on 2026-12-22 (Frama-C 32.1, Eva only, `-eva-precision 1`; a 40-program pilot, so these are estimates):
about 0.9 s of CPU per program, about 40 KB of output per program. That makes 140,793 programs roughly 35 CPU-hours
(about 2–3 h on 16 cores) and about 6 GB. Selection compiles about 290k unique files once (about 1 h on 14 cores,
cached in `compile_cache.sqlite`); decontamination takes minutes. Programs Frama-C cannot parse (for example K&R
implicit `int`) are logged as failures.

Then the training tasks, with the plan's quality controls (minutes on a workstation):

```bash
uv run python scripts/p2/soundness.py --manifest data/p2/decontam/kept.jsonl --facts-root data/p2/codenet/facts \
    --codenet "$CODENET" --out data/p2/soundness --jobs 16          # E1 spot check, docs/soundness.md
uv run python scripts/p2/build_tasks.py --manifest data/p2/decontam/kept.jsonl --facts-root data/p2/codenet/facts \
    --out data/p2/tasks --decontam data/p2/decontam --soundness data/p2/soundness/soundness.json --jobs 16
```

`build_tasks.py` drops programs where Eva cuts paths that real runs take (its "never executes" answers would then
be wrong): a property invalid on a reached statement (an uninitialized read, a function falling off its end), a
statement no execution gets past (Nonterm; accepted programs terminate), a run of E1 that contradicted Eva
(`--soundness`), more than half the statements dead (`--max-dead-ratio`), or a `scanf` format with `%[...]` or
`%Nc` (Frama-C's model writes only the first character). It keeps only questions with a reason to be asked
(`fixpoint.meaning`, docs/decisions/2026-12-23-meaningful-questions.md), before the per-family cap. It answers reachability from all the
statements of a line and drops questions asked twice with different answers. It generates tasks with `fixpoint.tasks` (the format of
`tasks/eval.jsonl`, at most `--max-per-family` per program and family), balances yes/no and pair families over the
whole corpus (`--balance 0.6`; natural rates in `balance.json`) and writes `tasks-NNNNN.jsonl` shards (shuffled
within each shard), `programs.jsonl` (why each program was or was not used) and `data_card.{md,json}`.
