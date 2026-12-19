Reviewed: 2306986cbd7e7c90a9242a889c6443540184796b
# Claude review: gemini/m1-repro-collector (risk low)
VERDICT: APPROVE

update_reproductions replaces only the seeds of collected targets, keeps explanation and used_in_results and every other entry, appends new targets with the defaults, and runs only when --reproductions is given. Tests cover all three cases with tmp_path. Minor, documented rather than changed: safe_dump drops YAML comments, so provenance goes in keys such as source. The PrimeVul spec was adjusted to match. (The Codex review did not run: Codex was unavailable.)
