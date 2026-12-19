Reviewed: e5f9ccc785a5af1d5dca7ac31f50e64072a467cc
# Claude review: gemini/m1-semcoder-budget (risk high)
VERDICT: APPROVE

Independently verified at the sources:
- semcoder_1030 trainer_state.json: global_step 346, epoch 1.994236311239193, num_train_epochs 2, train_batch_size 16;
- semcoder_s_1030: 794 steps, epoch 1.9974842767295597;
- HF datasets-server: PyX has 93,456 rows;
- SemCoder src/utils.py: max_training_seq_length default 1216, and eval_dataset_size is present.

Arithmetic re-derived: ceil(88,783 / 128) = 694 micro-batches, 694 / 4 = 173.5, floored to 173 steps per epoch, x 2 = 346.

Matching the released checkpoint (346 steps) rather than the paper's naive 365 is the fair choice: it avoids a ~5% step advantage for Fixpoint. Unresolved items (main-run max length, SemCoder-S row count) are flagged, not guessed. They apply equally to every Fixpoint arm on that base.

## Round 2 resolution (Claude)
Codex's two rounds point in opposite directions: round 1 said matching 346 trainer steps gives Fixpoint more updates, and round 2 said matching 332 updates gives it less data. Both are true, and no budget matches both. I chose 332 updates as the primary budget, because it never favors Fixpoint, with a pre-stated sensitivity run at 346 steps; a claim must hold at both. SemCoder-S's 203,414 examples is marked as a working assumption. Review rounds are capped at two, so this is the orchestrator's judgment.
