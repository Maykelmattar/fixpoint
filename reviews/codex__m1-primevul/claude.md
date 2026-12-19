Reviewed: 96d74fccccaa20278d69442108329552fc1a58c6
# Claude review: codex/m1-primevul (risk high)
VERDICT: APPROVE

Checked against the authors' code (DLVulDet/PrimeVul: os_expr/run_ft.py, os_expr/model.py, calc_vd_score.py, README):
- Recipe: single-logit sigmoid head and their BCE (config.num_labels = 1 for roberta), linear warmup/decay over 1,000 warmup steps, AdamW lr 2e-5, eps 1e-8, weight decay 0, grad norm 1.0, batch 64/128, block 512, 10 epochs, seed 123456. Best validation F1 is checked every 1,000 global steps and at each epoch end, as with --evaluate_during_training. Prediction is prob > 0.5.
- VD-S: O(N log N) sweep, tested against a brute-force reference with ties (largest FPR <= 0.005, FNR at that threshold).
- Data: the original release is six JSONL files on Drive (folder 19iLaNDS0z99N8kB_jBRTmDLehwZBolMY), not a zip. fetch_data.sh primevul pins the sizes of the four files the runner needs (458 MB) and builds the smoke subset. The download itself waits for the human.
- Paired metrics come only from primevul_test_paired.jsonl, as consecutive rows with labels {1,0} and a shared non-empty commit_id. Anything else raises, and collection carries n_paired.
- Gap: train.py was never executed (this machine has no torch). The cluster K4 smoke run is its first execution.
