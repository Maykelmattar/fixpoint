Reviewed: 7e74cba (follow-ups A and C applied in 3ef8ffc)

Independent review by a fresh Claude subagent; two rounds.

Round 1 (3f0832f/ef4f697): CHANGES REQUESTED.
- blocking: a one-line `else x;` shared the key of the code around it (17.6% of CodeNet programs have one);
- blocking: upper-case variables (`N` read by scanf) were treated as constants;
- blocking: names_its_array matched the question's own indexing, so it dropped indexed pointers (231 drops with another answer on 3 shards);
- blocking: eval additions on function-only prompts depended only on unseen callers.
- non-blocking: macro loops, switch fall-through, labels and `assert` in same-fact keys; set_by_constant after a braceless line; ValueError instead of assert; doc wording.

Round 2 (7e74cba): APPROVE. Every blocking finding was fixed and checked with the same probes and on 3 shards. Remaining items:
- A: a parameter changed later in the question's loop. Fixed in 3ef8ffc (loop_end).
- B: in function views, only the first name of a declaration list is seen. No effect: CodeNet prompts show the whole program.
- C: one addition had a near-full range. Fixed in 3ef8ffc (width >= 2^31 rejected).
- D: a few additions read off an assert or a call. Minor.
- E: K&R definitions, and no_inputs for globals in function views. Rare, no current effect.

The eval v2 rebuild is byte-for-byte reproducible and the report matches the doc.
