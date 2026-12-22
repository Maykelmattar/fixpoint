/* Analysable model of qsort for Eva (fixpoint Phase 2; spec key `library:`, analysed but not mined for facts).

   Frama-C's libc specifies qsort in ACSL only, so Eva never analyses the comparator and reports it as never called
   (refuted by real runs: docs/soundness.md, E1). This model over-approximates every conforming qsort, glibc's
   included: it calls the comparator any number of times on pointers to any elements of the array, and may overwrite
   any element with any other one, so after the call each element holds one of the values the array held before (a
   superset of every permutation). Comparator call counts and the order of the result are therefore not modelled
   precisely, by design: a deterministic sort would claim one comparison sequence and one order, which other
   implementations (and glibc on equal keys) contradict. Elements are copied with memmove, not through char: Eva
   treats a char read of uninitialized struct padding as undefined behaviour and would cut those paths. Comparator
   pointer arguments point into the array (glibc may pass pointers to copies of elements, with the same values). */
#include <stddef.h>
#include <string.h>
#include "__fc_builtin.h"

void qsort(void *base, size_t nmemb, size_t size, int (*compar)(const void *, const void *)) {
  char *b = base;
  if (nmemb < 2)
    return;
  while (Frama_C_nondet(0, 1)) {
    char *x = b + Frama_C_size_t_interval(0, nmemb - 1) * size;
    char *y = b + Frama_C_size_t_interval(0, nmemb - 1) * size;
    compar(x, y);
    if (Frama_C_nondet(0, 1))
      memmove(x, y, size);
  }
}
