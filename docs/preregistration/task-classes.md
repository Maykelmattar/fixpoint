# Task classes

PLAN ("The central idea") splits benchmarks by the kind of question they ask.
- **all-or-some-executions:** "can this happen on some input" or "never on any input". A sound analyzer answers
  these.
- **input-specific:** "what happens on this input". A trace answers these.

Every benchmark gets its class here before any result. RQ2's predictions are stated per class.

| benchmark | class | reason |
|---|---|---|
| Devign | all-or-some-executions | Is the function vulnerable on some input? (PLAN) |
| ReVeal | all-or-some-executions | Same question as Devign (PLAN) |
| D2A | all-or-some-executions | Same question; labels come from a static analyzer's reports (PLAN) |
| PrimeVul | all-or-some-executions | Same question, on vulnerable/patched pairs (PLAN) |
| POJ-104 | all-or-some-executions | Do two programs solve the same problem, i.e. compute the same output on every valid input? No input is given. Not in PLAN's list; proposed here |
| REval coverage and reachability | all-or-some-executions | Reachability over executions (PLAN) |
| Static-facts families (Phase 2 tasks) | all-or-some-executions | Facts over all executions (PLAN) |
| TRACED execution estimation | input-specific | Path and values for one given input (PLAN) |
| CRUXEval output and input prediction | input-specific | One given input or output (PLAN) |
| CRUXEval-X | input-specific | CRUXEval in other languages |
| LiveCodeBench code execution | input-specific | Output for one given input (PLAN) |
| REval program state | input-specific | State for one given input (PLAN) |

Benchmarks of later experiments (EvalPlus, SWE-bench Verified, the LLM PrimeVul setting) are added here before
their first result.
