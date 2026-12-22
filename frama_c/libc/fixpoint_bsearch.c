/* Analysable model of bsearch for Eva (fixpoint Phase 2; spec key `library:`, analysed but not mined for facts).

   Frama-C's libc specifies bsearch in ACSL only, so Eva never analyses the comparator. This is glibc's algorithm
   (midpoint (lo + hi) / 2, compar(key, element)), so comparator calls and results follow the traced runs exactly;
   it does not cover libcs that probe in another order. */
#include <stddef.h>

void *bsearch(const void *key, const void *base, size_t nmemb, size_t size,
              int (*compar)(const void *, const void *)) {
  const char *b = base;
  size_t lo = 0, hi = nmemb;
  while (lo < hi) {
    size_t mid = (lo + hi) / 2;
    const char *p = b + mid * size;
    int c = compar(key, p);
    if (c < 0)
      hi = mid;
    else if (c > 0)
      lo = mid + 1;
    else
      return (void *)p;
  }
  return NULL;
}
