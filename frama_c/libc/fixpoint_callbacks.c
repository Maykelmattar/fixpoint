/* Analysable models of the libc functions that call back into user code (fixpoint Phase 2).

   Frama-C's libc gives qsort and bsearch ACSL specifications only, so Eva never analyses the comparator:
   it reports the comparator as never called and its lines as dead, which real runs contradict (E1 check,
   docs/soundness.md). Targets that call these functions list this file under `library:` in their spec:
   Eva analyses these bodies, so comparators are analysed with the elements they are given, while no facts
   are mined from this file itself. Any conforming in-place qsort calls the comparator on pointers to array
   elements; facts about the comparator's pointer arguments describe this implementation (another libc may
   pass a pointer to a temporary copy of an element, with the same value). */
#include <stddef.h>

static void fixpoint_swap(char *x, char *y, size_t size) {
  for (size_t k = 0; k < size; k++) {
    char t = x[k];
    x[k] = y[k];
    y[k] = t;
  }
}

void qsort(void *base, size_t nmemb, size_t size, int (*compar)(const void *, const void *)) {
  char *b = base;
  for (size_t i = 1; i < nmemb; i++)
    for (size_t j = i; j > 0 && compar(b + (j - 1) * size, b + j * size) > 0; j--)
      fixpoint_swap(b + (j - 1) * size, b + j * size, size);
}

void *bsearch(const void *key, const void *base, size_t nmemb, size_t size,
              int (*compar)(const void *, const void *)) {
  const char *b = base;
  size_t lo = 0, hi = nmemb;
  while (lo < hi) {
    size_t mid = lo + (hi - lo) / 2;
    int c = compar(key, b + mid * size);
    if (c == 0)
      return (void *)(b + mid * size);
    if (c < 0)
      hi = mid;
    else
      lo = mid + 1;
  }
  return NULL;
}
