Reviewed: 357102d3a93cd1938d2cff5b6a08e4acf51be11d
# Claude review: gemini/cruxeval-x-harness (risk high)
VERDICT: APPROVE (after Claude's fixes below)

- Integrity fix: the scorer used every problem available in each language as the denominator (733 for C++). The paper's benchmark is the problems aligned across languages (Section 2.3.3, "500 entries"). That is 501 ids present in all 19 languages of the release, and the published numbers use it: the authors' released phi-1 Java outputs give exactly the leaderboard's 2.8 / 4.6 on it, against 2.9 / 3.6 over all 698 problems. score.json now carries aligned_scores and aligned_average as primary and keeps the all-available scores as diagnostic. A test pins the phi-1 leaderboard reproduction.
- Published targets filled from arXiv 2408.13001v2 Table 2, CodeLlama-Instruct 7B row: C++ input 36.0, output 35.6. The same row's Java cells (38.2 / 24.4) match the leaderboard, a cross-check on the row. The table prints no per-model average, so the two average targets stay null with our computed means noted.
- The wrapper matches script/infer_vllm.bash: raw 3-shot prompts (gen_result gets "no", so no chat template), greedy decoding (Section 3.1), stop [/ANSWER], scoring through the authors' MultiPL-E evaluators during inference. The patch is minimal (stop as a list, --model_path, lazy imports, py maps) and applied idempotently.
- Merged main (REval): resolved .gitmodules, setup_envs.sh (all three patches), README and plan_index by keeping both sides.
Not executed on a GPU.
