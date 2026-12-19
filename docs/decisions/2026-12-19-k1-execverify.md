# K1: ExecVerify as the LLM execution control and baseline

**Decision.** On Qwen2.5-Coder-7B, ExecVerify (RL with rewards verified against interpreter traces, 2026) is the LLM-regime execution control. Its reported numbers are reproduced first (CRUXEval-O 61.0 to 85.6, LCB-Exec 58.0 to 82.3, about 119K snippets; docs/LITERATURE.md), then its recipe is rerun at our compute budget as the execution arm against Fixpoint (docs/PLAN.md, LLM regime).

**Why.** K1 found it the strongest recent execution-RL method on our base model. Comparing Fixpoint with a weaker execution method would overstate the value of static facts.

**Fairness.** Rule 1: the rerun matches base, steps, tokens and decoding with the Fixpoint arm; its published numbers are a reproduction target (M1), not a comparison row.

**What would change it.** If the recipe cannot be rerun (code or data unreleased by M5), the published checkpoint or numbers are reported as a reference only and the execution control falls back to our own trace-reward RL on the same base, stated as a limitation.
