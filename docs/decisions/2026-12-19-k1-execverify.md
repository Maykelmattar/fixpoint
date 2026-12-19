# K1: ExecVerify as the LLM execution control and baseline

**Decision.** ExecVerify (2026: SFT then GRPO with rewards from interpreter-checked questions on about 119K Python snippets) plays two separate roles (docs/LITERATURE.md; docs/PLAN.md, LLM regime):
1. **Reproduction target (M1).** Its published Qwen2.5-Coder-7B-Instruct numbers (CRUXEval-O 61.0 to 85.6, LiveCodeBench-Exec 58.0 to 82.3) are reproduced through our harness from its released checkpoint or recipe. This is a reference row, not a comparison arm.
2. **Not the matched execution control.** E9's execution control stays as docs/PLAN.md defines it: CodeI/O-style input/output prediction on the same runnable C programs, with Fixpoint's initialization, data size, training stages and compute. ExecVerify's next-statement and variable-value questions are not used there, so the plan's single definition holds and the only difference from Fixpoint is the training signal. Whether an ExecVerify-style trace-question arm should be added is a separate decision for the human (it would be an extra arm, not a replacement).

**Why.** K1 found it the strongest recent execution-RL method on our base model. Comparing Fixpoint with a weaker execution method would overstate the value of static facts.

**Fairness.** Rule 1: the matched execution arm differs from Fixpoint only in the training signal (base, steps, tokens, data size, decoding and precision are equal). The Instruct checkpoint and Python data appear only in the reproduction row.

**What would change it.** If the recipe cannot be rerun (code or data unreleased by M5), the published checkpoint or numbers are reported as a reference only and the execution control falls back to our own trace-reward RL on the same base, stated as a limitation.
