Reviewed: 3333a0970faf36ef1ccf143db5bf9d79c0ef8802
# Claude review: codex/k2-tracer (risk high)
VERDICT: APPROVE

All tests run with live gdb outside the Codex sandbox (239 passed, 6 skipped).

- Round 1 (Gemini, 3 majors and 3 minors), all fixed with regression tests:
  - arrays are KNOWN only at 64 elements or fewer in total, all of them known; larger arrays get a 64-element preview;
  - a later shadowing declaration no longer hides the outer variable;
  - CRLF outputs are normalized before comparison;
  - the killpg timeout race is handled;
  - stops on the same line are keyed by frame;
  - signal exits are tested.
- Round 2 (Gemini) major, confirmed by a probe: statements on the opening-brace line were dropped. Breakpoints now start at GDB's own post-prologue address (the `break function` location), and only the x86-64 stack-protector setup entry (`%fs:0x28`), which GCC attributes to the brace, is skipped. Regression tests cover brace-line statements with correct argument values, and recursion on one line.
- Round 2 minors:
  - line-0 entries are filtered;
  - stops are keyed by the frame pointer, O(1) per stop instead of a full stack walk;
  - the stale sentence was removed from the decision doc.
- Pre-existing limitation, now documented in the decision doc: a loop whose condition and body share one line appears once per entry, because GDB's line table lists only statement-start addresses. The K2 validation reports how often this occurs.
- The validation on 100 CodeNet programs waits on the dataset download, which the human must approve.
