// Memory traffic for cores with caches: strided writes over 16 KiB (many conflict misses and dirty
// evictions in a small cache), read-modify-write passes, byte/halfword stores, then a checksum.
#include <stdint.h>
#define WORDS 4096
static uint32_t buf[WORDS];
volatile uint32_t result;
int main(void) {
  for (int i = 0; i < WORDS; i++) buf[i] = (uint32_t)i * 2654435761u;
  for (int pass = 1; pass <= 3; pass++)
    for (int i = (pass * 7) % 64; i < WORDS; i += 64 + pass)       // stride ~1 KiB in words/4
      buf[i] ^= (uint32_t)pass << (i & 15);
  for (int i = 0; i < WORDS; i += 256) {                           // 1 KiB apart: same set
    ((volatile uint8_t *)&buf[i])[1] = (uint8_t)i;
    ((volatile uint16_t *)&buf[i + 1])[1] = (uint16_t)(i * 3);
  }
  uint32_t sum = 0;
  for (int i = WORDS - 1; i >= 0; i -= 3) sum = (sum << 5 | sum >> 27) ^ buf[i];
  result = sum;
  return 0;
}
