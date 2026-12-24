Reviewed: 6dee907

Independent Claude reviewer (fresh subagent): approve. No blocking findings.
- **Checked and correct:**
  - The default `--probe-steps 0` leaves the recipe unchanged.
  - probe() reuses main()'s closures correctly.
  - The projection formula: 28,820 steps and 38 evaluations.
  - The job's paths, its exit-status handling and seed checks.
  - The notebook: no credential leak to the job, and the checkpoint sha256 is the same file `select_lr.py` hashes.
  - The upload excludes weights, and the dataset slugs are legal.
  - tests/test_primevul.py passes.
- **Suggestions, applied after review:**
  - The probe requires an A100 too.
  - Each result folder records its commit, model, seed and checkpoint (`provenance.txt`, `checkpoint.txt`).
  - The job checks the TRACED checkpoint's sha256.
  - A step's time includes fetching its batch, and the reserved peak memory is recorded.
  - Test and paired predictions count as 1.06 validation passes, not 2.
  - The pricing adds the job's setup time.
- **Heads-up:** fp32 at batch 64 × 512 may need more than a 40 GB A100. In that case the decision record calls for an
  amendment.
- Round 2 (0896e54): approve once a stray file `--help` (a reviewer-made copy of the old notebook) is removed; removed, and 1.05 set to 1.06.
