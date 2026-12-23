# Fixpoint on top of published methods; execution estimation always reported

Requested by the project owner on 2026-12-23: compete with TRACED and the other execution-trained methods in two ways. First, replace their signal with static facts and evaluate on the same evaluations, which the plan already did (E3 and the same-base comparisons). Second, add Fixpoint to their models and evaluate on everything they evaluated.

## Decision

- **New experiment E25 (core): published checkpoints + Fixpoint.** Each released execution-trained checkpoint gets Fixpoint training on top: TRACED for the encoder, and SemCoder and CodeI/O for the LLMs. Each is compared with the same checkpoint plus a compute-matched control, and with the checkpoint as released.
  - The control is MLM on the same C code for the encoder, and format-control training for the LLMs.
  - Every arm is evaluated on every benchmark the method's own paper reports, through our harness and reproduced first (fairness rule 2).
  - The claim "static facts add to execution" needs X + Fixpoint > X + control.
  - The core scope is TRACED plus one LLM checkpoint (CodeI/O on Qwen2.5-Coder-7B, the core LLM pair). The other checkpoints run in M5 as Extension A.
- **Execution estimation is no longer "regenerate or drop".** It is regenerated with the K2 collector, our TRACED-compatible tracer, and reported for every encoder arm. If TRACED's checkpoint misses its published numbers, both numbers are shown and the difference is explained, as rule 2 requires for any baseline.
  - E25's pre-registration fixes a non-inferiority margin for "without losing its input-specific skills" (RQ2), and names any checkpoint beyond SemCoder and CodeI/O.
  - Execution estimation is also how E25 tells whether Fixpoint training erases TRACED's execution skills.

## Alternatives considered

- **Only E14, both signals trained from the same start.** Rejected because it answers a different question. E14 asks whether combining the two signals is better than either one. E25 asks whether Fixpoint improves the published models themselves. Both stay in the plan.
- **No control for E25.** Rejected: any further training can raise a score, so the matched control isolates the facts (fairness rule 1).
