---
id: m0-bringup
title: M0 cluster bring-up scripts and K4 pilot configs with pre-registration
milestone: M0
plan_sections: ["Milestones and order of work: M0", "Before kickoff: K4", "Compute and infrastructure"]
experiments: [K4-encoder, K4-llm]
agent: codex
risk: high
status: done
blocked_reason: ""
created: 2026-12-19
done: 2026-12-19
---
# Goal
Everything the human needs to bring the cluster up and run the K4 pilot, as commands to copy. Agents never run
cluster jobs.

# Deliverables
1. `scripts/cluster/`: `build_images.sbatch` (Apptainer build of containers/train.def and containers/analyzers.def on
   a GPU node), `smoke_rl.sbatch` (training/smoke.toml through prime-rl, 2 GPUs), `extract_clamp.sbatch` (analyzer
   image on the clamp fixture). Reuse scripts/train.sbatch and scripts/extract.sbatch where they fit; no new
   frameworks. Site specifics (partition, account, paths) come from environment variables with clear errors.
2. `docs/cluster.md`: exact commands in order, expected outputs, how to tell the M0 gate passed (one real RL step;
   clamp facts extracted), and where logs land.
3. K4 pilot as two top-level groups (encoder and LLM arms cannot share one group.yaml):
   `experiments/K4-encoder/` (small encoder run, reduced corpus, one seed, on ReVeal and a PrimeVul subset) and
   `experiments/K4-llm/` (first real RL steps on Qwen3-1.7B with balanced tasks, `fixpoint tasks --balance`).
   Each passes `scripts/fairness/check_group.py`.
4. `docs/preregistration/K4-encoder.md` and `docs/preregistration/K4-llm.md` from docs/preregistration/TEMPLATE.md:
   question (does any signal appear, do the pipelines hold at scale), arms, seed, metrics, what counts as no signal.
   The human approves them in the PR.
# Acceptance
`bash -n` on every script; check_group passes on K4-encoder and K4-llm; `uv run pytest -q` passes.
