# PicoRV32 (CATCH_MISALIGN=1) traps on a misaligned load and halts.
  .section .text.start
  .globl _start
_start:
  la   a0, data
  lw   a1, 0(a0)
  lw   a2, 2(a0)
  add  a3, a1, a2
  .data
  .balign 4
data: .word 0x11223344, 0x55667788
