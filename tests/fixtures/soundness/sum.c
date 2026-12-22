#include <stdio.h>
int main(void) {
  int n, i = 9;
  scanf("%d", &n);
  int s = 0;
  for (i = 0; i < 3; i++) {
    s += i;
  }
  if (n > 100) {
    printf("big\n");
  }
  s = s + n;
  printf("%d\n", s);
  return 0;
}
