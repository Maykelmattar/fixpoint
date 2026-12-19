# K1: add SV-TrustEval-C to the robustness suite

**Decision.** SV-TrustEval-C (structure and semantic reasoning questions on C vulnerability code, with counterfactual variants) joins the robustness suite next to Semantic Trap V2P/V2N and ALERT renaming (docs/PLAN.md; docs/LITERATURE.md).

**Why.** Label accuracy on Devign or ReVeal can come from surface patterns. SV-TrustEval-C's counterfactual questions test whether a model reasons about the vulnerability's root cause; the published Llama3.1-8B drop on counterfactuals (36.9% to 12.3%) shows the failure mode it detects. This addresses the K1 shortcut-learning risk.

**Fairness and leakage.** Test items are protected in `configs/protected_data.yaml`; all arms are evaluated with the same prompts and decoding; no checkpoint is selected on it.

**What would change it.** If its question format cannot be scored for encoder models, it is used only in the LLM regime, stated in the paper.
