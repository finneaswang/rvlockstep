// Insertion sort + checksum over a pseudo-random array (LCG). No libc.
#define N 64
static unsigned int a[N];
static unsigned int lcg(unsigned int *s) { *s = *s * 1103515245u + 12345u; return *s; }
volatile unsigned int result;
int main(void) {
  unsigned int seed = 0xC0FFEEu;
  for (int i = 0; i < N; i++) a[i] = lcg(&seed);
  for (int i = 1; i < N; i++) {
    unsigned int k = a[i]; int j = i - 1;
    while (j >= 0 && a[j] > k) { a[j + 1] = a[j]; j--; }   // unsigned compare
    a[j + 1] = k;
  }
  unsigned int sum = 0;
  for (int i = 0; i < N; i++) sum = (sum << 1 | sum >> 31) ^ a[i];
  result = sum;
  return 0;
}
