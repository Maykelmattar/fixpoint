/* Nonterm fixture: spin() never returns, main reaches it only when v == 3. */
volatile int v;

void spin(void) {
  while (1) v++;
}

int main(void) {
  int a = v;
  if (a == 3) spin();
  return a;
}
