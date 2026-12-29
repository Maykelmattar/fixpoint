# The LLM regime on the free tiers: what fits

Status: **decided 2026-12-29: option 1** (the owner: "Encoder + 1.7B pilot"). The encoder study is the paper's core,
and the LLM regime is reduced to one Qwen3-1.7B pilot on a single Colab A100, registered before it runs. Nothing
here changes a registered run. It records what the LLM regime
(M5: E7 to E10, the same-base pairs, E25's LLM part, E22 to E24) would need, against the compute the project allows:
Kaggle's free T4 x2 (about 30 h a week), the Colab units included in Google AI Pro (200 a month) and this laptop
(T600, 4 GB). Paid compute, bought units and credits are excluded.

## What is checked (from the repository)

- **prime-rl runs on neither free tier as set up.**
  - It needs at least 2 GPUs, one for vLLM and one for the trainer (HANDOFF.md). In the pinned code (a566e5d8e,
    under `third_party/prime-rl/`) the inference and trainer GPUs are disjoint (`src/prime_rl/utils/process.py:61-69`),
    and the NCCL weight broadcast needs at least two
    (`packages/prime-rl-configs/src/prime_rl/configs/rl.py:271-277`). A Colab session has one GPU.
  - On Kaggle's two T4s (Turing, SM75) the attention is the hard limit. The trainer config allows only FlashAttention
    (`AttnImplementation`: `flash_attention_2`, `_3`, `_4` or `auto`; `packages/prime-rl-configs/src/prime_rl/configs/trainer.py:27`).
    `auto` resolves to FlashAttention 2 on a T4 (`src/prime_rl/trainer/model.py:835-856`), and FlashAttention 2
    supports Ampere (SM80) and newer only.
  - The FSDP policy also hard-codes bf16 compute parameters (`model.py:438`; master weights stay fp32). A T4 has no
    hardware bf16, so that would be slow even where PyTorch emulates it.
- **Memory for full fine-tuning.** Mixed-precision AdamW keeps about 16 bytes per parameter: bf16 weights and
  gradients, fp32 master weights and two fp32 moments. That is before activations and, for RL, before the vLLM copy.
  - Qwen3-1.7B: about 27 GB. Its weights and optimizer fit a Colab A100 of 40 or 80 GB, but not a T4 (about
    16 GB). On 40 GB, with `training/rl.toml`'s 16,384-token sequences and vLLM in the same process, it is tight and
    untested.
  - Qwen3-4B: about 64 GB. It fits only the 80 GB A100, without room for a colocated vLLM.
  - 7 to 8B, the same-base pairs with CodeI/O and SemCoder: about 112 to 128 GB. It fits no free GPU without
    offloading the optimizer to CPU memory, 8-bit optimizers, LoRA or 4-bit training. PLAN already rules out 4-bit
    for reported numbers ("Compute and infrastructure"), and LoRA changes the recipe the same-base pairs compare.
- **Colab units are already booked.** PrimeVul's remaining 9 runs (`mlm` at seed 123456, then seeds 42 and 43 for
  four arms) cost about 48 units each, about 430 units in all (`agent-tasks/primevul-colab.md`). That plan puts them
  on the December balance and the January and February grants (`docs/decisions/2026-12-25-primevul-precision.md`:
  about 584 units over three grants), and part of March's if the current balance is already spent.
  - **Update (2026-12-29):** the balance was 8.08 units and a run costs about 58 to 59 in practice, so the 9 runs
    take about 530 units and end with the March grant (`agent-tasks/primevul-colab.md`).
- **Kaggle's quota** (Claude's estimate from `agent-tasks/e2-finetune-path.md`, which gives no end date): the week of
  2027-01-02 is planned in full (about 9.7 h of pretraining and 15 h of M1 runs), and E2 fine-tuning needs about
  25 h after it, so E2 takes the quota to at least mid-January. Execution estimation for E3 follows, and its time per
  run is not measured yet.

## Estimate of one RL run (not measured)

`training/rl.toml` asks for 300 steps of 256 rollouts each, with up to 4,096 completion tokens. Its model is
Qwen3-4B; applying its schedule to Qwen3-1.7B is an assumption. On the static-facts baseline, 30 of 100 Qwen3-1.7B
episodes reached the token limit (PLAN, "Current state").
- **Generated tokens:** at least 300 × 256 × 0.3 × 4,096 ≈ 94M from the episodes that hit the limit alone, and at
  most 300 × 256 × 4,096 ≈ 315M. So about 100M to 300M per run.
- **Generation time on one A100:** no throughput has been measured on our tiers. At an assumed 3,000 to 10,000
  tokens per second for a 1.7B model under vLLM, 94M to 315M tokens take about 2.6 to 29 h.
- **Not counted:** the training passes, and the periodic evaluations (every 25 steps on the 564-task eval set, up to
  about 12 × 564 × 4,096 ≈ 28M more tokens).
- **Units:** at 9.59 to 13.1 units per hour (the 40 GB and 80 GB A100s, `docs/decisions/2026-12-25-primevul-precision.md`),
  generation alone costs about 25 to 380 units per 1.7B run, up to about two months of grants.
- **E7 to E10 on 1.7B alone** train five arms (PLAN, "LLM regime: the arms"): format control, execution control,
  Fixpoint SFT, Fixpoint RL and Fixpoint SFT + RL. Priced as five RL runs, a rough figure since SFT costs less and
  SFT + RL more, that is about 125 to 1,900 units for generation alone, before seeds, the 7 to 8B pairs, E25 and E22
  to E24.

## Consequence

On the free tiers, the encoder study (M3, M4) is the paper that can be finished. PLAN already makes it the headline
("Overview": the encoder comparison with TRACED is the headline result; the LLM regime strengthens it). The LLM
regime as planned does not fit: its 7 to 8B same-base comparisons fit no full-fine-tuning setup on a free GPU, and
its 1.7B ablations would take from under one month to about ten months of Colab grants, generation alone, once
PrimeVul's runs are done.

## Options for the owner

1. **Encoder paper first, with a small LLM pilot.** Finish M3 and M4 on Kaggle and Colab. Then run one LLM
   comparison on Qwen3-1.7B (Fixpoint RL against the format control) on a single Colab A100. That needs a
   single-GPU RL trainer instead of prime-rl, for example one that runs vLLM inside the training process, and a
   shorter run. It would be reported as a pilot, not as PLAN's LLM study. It needs a PR that changes PLAN's LLM
   recipe and a pre-registration before it runs.
2. **The cluster in `docs/cluster.md`, if it is available to the owner.** The LLM regime then runs as planned.
   Claude writes the commands, and the owner runs them (HANDOFF.md).
3. **Paid compute:** excluded by the project's rule.

Whichever is chosen, a one-hour Colab probe (about 10 to 13 units) should measure generation throughput and step
time before any LLM run is priced or registered.

## What does not need the GPU decision

- **LLM evaluation of Qwen3-1.7B** (CRUXEval, REval, EvalPlus) through vLLM needs one GPU: its fp16 weights are
  about 3.4 GB, so a T4 holds them by memory, though vLLM on a T4 is not tested here. The local T600's 4 GB is too
  small once the KV cache is counted.
- **The CodeNet question set,** which every LLM arm trains on, is rebuilt on the CPU with the current rules
  (`docs/decisions/2026-12-25-loop-bound-type-bounds.md`).
