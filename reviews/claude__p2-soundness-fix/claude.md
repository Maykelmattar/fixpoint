Reviewed: 677080cd73c86436ce7d87a735ed6e5f0aaf4650

Verdict: approve. Independent review by a fresh Claude agent (the reviewer of #33, re-checking its own findings):
no blocking issues. Reran its real-Frama-C counterexamples: flt.c 8/8 values pass; uninit.c's 4 former false
violations are in possible_ub; a new callee-overflow case (ub2.c) is caught via the callee's alarm line.
No hole found in the first-UB argument (callee alarms are traced steps; libc preconditions sit on the call line;
GCC executing a statement's later line first only affects incomplete lines, which are not compared).

Noted, not blocking (follow-ups):
- The check is weaker: any Unknown alarm, even one the run never triggers, moves later violations to possible_ub.
  A -fsanitize=undefined rerun would separate real undefined behavior.
- Real analyzer gap found: Eva's qsort stub never calls the comparator, so comparators get called:false and
  dead-line facts. To be handled before training data is generated.
