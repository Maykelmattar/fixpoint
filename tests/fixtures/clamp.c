/* Small program whose Eva facts are known in advance (see tests/test_extract.py). */
int table[10];

int clamp_store(int x) {
  if (x < 0) x = 0;
  if (x > 9) x = 9;
  table[x] = 1;
  return x * 2;
}

int main(void) {
  int sum = 0;
  for (int i = 0; i < 5; i++)
    sum += clamp_store(i * 3 - 2);
  int never = 0;
  if (sum < 0)
    never = 1;
  return sum + never;
}
