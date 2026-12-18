// M-extension corner cases (div by zero, INT_MIN / -1, mulh signs) + an LCG mix. No libc.
volatile unsigned int result;
static const int v[] = {0, 1, -1, 7, -7, 0x7fffffff, (int)0x80000000, 12345, -54321, 3};
int main(void) {
  unsigned int acc = 0x1234567u;
  for (unsigned i = 0; i < sizeof v / sizeof v[0]; i++)
    for (unsigned j = 0; j < sizeof v / sizeof v[0]; j++) {
      int a = v[i], b = v[j];
      long long p = (long long)a * b;
      unsigned long long up = (unsigned long long)(unsigned)a * (unsigned)b;
      acc ^= (unsigned)p ^ (unsigned)(p >> 32) ^ (unsigned)(up >> 32);
      acc = acc * 2654435761u + (unsigned)a / (unsigned)(b ? b : 1);
      // RISC-V defines these; compiler emits div/rem directly
      int q, r; unsigned uq, ur;
      __asm__ volatile("div %0,%1,%2" : "=r"(q) : "r"(a), "r"(b));
      __asm__ volatile("rem %0,%1,%2" : "=r"(r) : "r"(a), "r"(b));
      __asm__ volatile("divu %0,%1,%2" : "=r"(uq) : "r"(a), "r"(b));
      __asm__ volatile("remu %0,%1,%2" : "=r"(ur) : "r"(a), "r"(b));
      acc += (unsigned)q ^ ((unsigned)r << 3) ^ (uq << 7) ^ (ur << 11);
    }
  result = acc;
  return 0;
}
