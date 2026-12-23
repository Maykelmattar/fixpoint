Reviewed: 9267512 (the remaining nit fixed after it)

Independent review by a fresh Claude subagent, two rounds.

Round 1 (519ce0c): CHANGES REQUESTED.
- Blocking: four places still said execution estimation could be dropped: PLAN.md Open issues and Risks, and the traced-codenet and unixcoder-codenet notes in plan_index.yaml.
- Nits:
  - Extension A did not mention E25.
  - The checkpoint list ended open ("any other").
  - An @ handle in the decision file.
  - The RQ2 non-inferiority margin was not fixed in a pre-registration.

Round 2 (9267512): APPROVE. All fixes were in.
- Leftover nit: the decision file said "M5"; it now says "M5 as Extension A".
- The "@Maykel" byline was already in PLAN.md before this PR.

Design checked against fairness rules 1, 2, 3 and 8. E25 compares the same checkpoint and compute, with only the signal changed. The claim is tested against the matched control, never against the checkpoint as released.
