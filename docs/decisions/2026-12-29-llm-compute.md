# The LLM regime on the free tiers: what fits

Status: **proposed, waiting for the owner.** Nothing here changes a registered run. It records what the LLM regime
(M5: E7 to E10, the same-base pairs, E25's LLM part, E22 to E24) would need, against the compute the project allows:
Kaggle's free T4 x2 (about 30 h a week), the Colab units included in Google AI Pro (200 a month) and this laptop
(T600, 4 GB). Paid compute, bought units and credits are excluded.

## What is checked (from the repository)

- **prime-rl runs on neither free tier as set up.**
  - It needs at least 2 GPUs, one for vLLM and one for the trainer, and refuses a 1-GPU split (HANDOFF.md). A Colab
    session has one GPU.
  - On Kaggle's two T4s (Turing, SM75) it meets two limits. Its FSDP policy hard-codes bf16 parameters
    (`third_party/prime-rl/src/prime_rl/trainer/model.py:438`, pinned a566e5d8e), and a T4 has no hardware bf16.
    Its default `attn = "auto"` resolves to FlashAttention 2 below SM90 (`model.py:835-851`), and FlashAttention 2
    supports Ampere (SM80) and newer only. Another attention setting is not tested here.
- **Memory for full fine-tuning.** Mixed-precision AdamW keeps about 16 bytes per parameter: bf16 weights and
  gradients, fp32 master weights and two fp32 moments. That is before activations and, for RL, before the vLLM copy.
  - Qwen3-1.7B: about 27 GB. It fits a Colab A100 of 40 or 80 GB, but not a T4 (about 16 GB).
  - Qwen3-4B: about 64 GB. It fits only the 80 GB A100, without room for a colocated vLLM.
  - 7 to 8B, the same-base pairs with CodeI/O and SemCoder: about 112 to 128 GB. It fits no free GPU. It would need
    LoRA or 4-bit training, and PLAN already rules out 4-bit for reported numbers ("Compute and infrastructure").
- **Colab units are already booked.** PrimeVul's remaining 9 runs (`mlm` at seed 123456, then seeds 42 and 43 for
  four arms) cost about 48 units each, about 430 units in all (`agent-tasks/primevul-colab.md`). At 200 units a month,
  that uses the grants of January to early March. Kaggle's quota goes to E2 and E3 until about the end of January
  (`agent-tasks/e2-finetune-path.md`).

## Estimate of one RL run (not measured)

`training/rl.toml` asks for 300 steps of 256 rollouts each, with up to 4,096 completion tokens. On the static-facts
baseline, 30 of 100 Qwen3-1.7B episodes reached the token limit (PLAN, "Current state").
- **Generated tokens:** at least 300 × 256 × 0.3 × 4,096 ≈ 94M from the episodes that hit the limit alone, and at
  most 300 × 256 × 4,096 ≈ 315M. So about 100M to 300M per run.
- **Generation time on one A100:** no throughput has been measured on our tiers. At an assumed 3,000 to 10,000
  tokens per second for a 1.7B model under vLLM, that is about 3 to 28 h. The training passes come on top.
- **Units:** at 9.59 to 13.1 units per hour (the 40 GB and 80 GB A100s, `docs/decisions/2026-12-25-primevul-precision.md`),
  about 50 to 400 units per 1.7B run, or up to two months of grants each.
- **E7 to E10 on 1.7B alone** train about five arms: format control, Fixpoint RL, Fixpoint SFT, SFT + RL, and the
  execution control. That is about 250 to 2,000 units, before seeds, the 7 to 8B pairs, E25 and E22 to E24.

## Consequence

On the free tiers, the encoder study (M3, M4) is the paper that can be finished. PLAN already makes it the headline
("Overview": the encoder comparison with TRACED is the headline result; the LLM regime strengthens it). The LLM
regime as planned does not fit: its 7 to 8B same-base comparisons fit no free GPU, and its 1.7B ablations would take
months of Colab grants that PrimeVul already uses.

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
