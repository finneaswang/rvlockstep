# PicoRV32 (ENABLE_IRQ=0) traps on an illegal instruction and halts: rvfi_trap then rvfi_halt.
  .section .text.start
  .globl _start
_start:
  li   a0, 1
  li   a1, 2
  add  a2, a0, a1
  .word 0x00000000
  add  a3, a2, a2
