Reviewed: 49e98c2

Independent Claude reviewer (fresh subagent), two rounds. The reviewer reran the full 200-program probe in scratch
both times.

- **Round 1 (first commit): request changes.**
  - Function parameters (`ParmVarDecl`) were not counted as loop-header variables, so the beyond-guard numbers were
    inflated (116 to 91 relations, 69 to 67 loops).
  - The comparison with the dependence plugin ("about half") was wrong: it is about 0.3 times.
  - The cost was wrong: it used the median, with no clang or z3. It is about twice the plugin, not as cheap.
  - Recommended: join intervals MOPSA wraps onto two lines, correct the soundness wording (the prints together cover
    every iteration), and state that the kinds of relations overlap.
- **Round 2 (49e98c2): approve.**
  - Every number matches the regenerated outputs and the reviewer's own rerun.
  - The optional wording nit (a single printed state, not the last one) was applied after.
