Reviewed: 10a9e2509b9f3ced555a673a8dd10faee5b1a131
# Claude review: codex/m1-semcoder-harness (risk high)
VERDICT: APPROVE

Checked against the authors' code at the pinned commits (ARiSE-Lab/SemCoder@edc4ad39 cruxeval_prompts.py and process_cruxeval.py; Robin-Y-Ding/LiveCodeBench@95141a6c code_execution.py):
- Round 1 left an extra blank line after the instruction in both CRUXEval prompts and in the LCB SemCoder prompt (upstream has a single newline). Fixed.
- The extractor was not a faithful port: upstream uses rfind("ANSWER]") when "\nANSWER]" occurs, falls back to offset 7 rather than 0, and takes the text between the first two "assert"s. It is now ported verbatim.
- New tests compare our prompts and extractor byte for byte with the upstream functions, copied verbatim into the test, on edge cases, with and without the prompt prefix. Both pipelines build raw = prompt + generation.
- Gemini's five round-1 findings are fixed: shard_0_raw.json input, if/elif prefix, closed ChatML turn, line labels, and tests on a patched tmp copy of the submodule.
- Not executed: needs a GPU of about 14 GB or more for the 6.7B checkpoints.
