Reviewed: 32d1e32

Reviewer: a fresh Claude subagent (general-purpose), 2026-12-26, three rounds. Verdict: approved at 32d1e32.

Round 1 (1e13d35): no blocking finding. The reviewer checked, against transformers 4.24 and accelerate 0.14:
- **Where weights get initialized:**
  - module construction, which still draws under `no_init_weights`;
  - `post_init`;
  - `_load_pretrained_model`'s missing-key initialization, with and without prefix removal.
- **The CPU random state:** with the pair heads on, the state after the model is built equals the state without
  them. This holds for a fresh build, a checkpoint with only the backbone (as unixcoder's) and a full checkpoint.
  Every other parameter is bitwise equal to origin/main's.
- **Up to the first batch:** nothing draws differently per arm. That covers the sampler seed, `datasets.map`, the
  optimizer, the scheduler and the DDP broadcast. With 2 processes, accelerate gives the sampler its own generator.
- **Per step:** the MLM masks, the DataLoader seed and the CUDA dropout draws line up, since the pair path has no
  random operation.
- **Arms without pair weights:** they behave exactly as before.
- **The new test:** it fails on origin/main, and on each half of the fix alone.

Round 1's nits were applied in 049ce6f:
- the heads' initial weights come from their own seed, inside the fork;
- the default initialization is documented;
- the test also loads a checkpoint with only the backbone, and compares every parameter outside the pair heads;
- the test no longer relies on variables left from the loop.

Round 2 (049ce6f): one blocking finding.
- **Problem:** `torch.manual_seed` inside the fork also reseeded CUDA, which `fork_rng(devices=[])` does not
  restore. On a GPU, the PDBERT-style arm's dropout would have run from seed s + 1.
- **Fix (32d1e32):** only the CPU generator is seeded, modulo 2**64. A new test asserts that building the heads never
  reseeds CUDA, and it fails on 049ce6f.

Round 3 (32d1e32): approved.
- 10 tests pass, and the CUDA test fails on 049ce6f.
- **On the real path** (`set_seed(42)`, then building the model): the queued CUDA seed stays 42 with the heads, and
  the CPU `initial_seed` is 42 after the model.

Nit, left as is: the heads use seed s + 1, the seed of a hypothetical next run. Pretraining uses only seed 42, and this
does not touch the comparison between arms.
