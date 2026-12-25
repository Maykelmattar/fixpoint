Reviewed: 68fa204

Independent Claude reviewer (a fresh subagent): APPROVE, no blocking findings.
- Checked Inout's `Inputs.statement` source: the zone is right for instructions (assignments, local initialisers,
  user and libc calls) and for if/switch/return; the definition lookup cannot raise once the statement has nodes;
  recursion runs clean; `Cil.is_in_libc` filters stdout/stdin, `__fc_errno` and `__fc_heap_status` and no user
  global; malloc'd blocks and string literals are kept.
- Ran eight programs of its own (structs, computed indices, FILE * reads, memcpy/qsort, sprintf/sscanf, function
  pointers, calloc): every program dependency kept, only stdout/stdin/heap state dropped.
- Recounted the probe numbers from the outputs and sorted all 609 dropped pairs: 593 through libc state, 16
  spurious in `data` (the PDG's merged strcpy/strlen/strcmp summary). Tests correct and not vacuous.

Nits, applied after review:
- The doc now splits the 609 into 593 libc-state pairs and 16 spurious ones.
- It notes what `prog_data` loses (an explicit read of errno, left out by design with strtok/rand/feof state), and
  what it over-keeps (a statement defining only an index that also shares libc state).
- The plugin's header comment names inout in the -load-module list.
- Two older label problems the reviewer found are recorded as open: implicit zero initialisers are not
  definitions, and libc specs without `\from` on the destination (strcat after strcpy).
