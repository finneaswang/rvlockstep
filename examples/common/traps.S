# Synchronous traps and machine-mode CSRs, checked instruction by instruction against Spike.
# Every CSR read in the handler (mcause, mepc, mtval, mstatus) lands in a register, so the
# lockstep compare checks the trap state. Ends in an infinite loop at _pass (use stop_pc).
# The misaligned accesses trap on cores without misaligned support and complete on cores that
# split them (give Spike the _zicclsm extension for those).
  .option norvc
  .section .text.start
  .globl _start
_start:
  la    t0, handler
  csrw  mtvec, t0
  li    s0, 0                   # trap counter
  # CSR read/write/set/clear on mscratch
  li    t0, 0x5a5a1234
  csrw  mscratch, t0
  csrrsi t1, mscratch, 0x5
  csrrci t2, mscratch, 0x14
  li    t0, 0x0f0f0000
  csrrc t3, mscratch, t0
  csrrs t4, mscratch, t0
  csrr  t5, mscratch
  csrr  t6, mhartid
  # mie / mstatus without enabling anything (MTIE only: cores may hardwire other mie bits)
  li    t0, 0x80
  csrw  mie, t0
  csrr  a0, mie
  csrw  mie, zero
  csrr  a1, mstatus
  # synchronous traps. The handler skips the store after this ecall: a core that lets the
  # squashed store write memory anyway is caught when `guard` is loaded back below.
  la    t1, guard
  li    t0, 0x5555
  ecall
  sw    t0, 0(t1)               # skipped by the handler
  ebreak
  .word 0x00000000              # illegal instruction (all zeros)
  .word 0xffffffff              # illegal instruction
  csrr  a2, 0x7ff               # access to an unimplemented machine CSR: illegal
  la    t1, data
  lw    a3, 1(t1)               # misaligned load
  lh    a4, 3(t1)
  sw    a3, 2(t1)               # misaligned store
  sh    a4, 1(t1)
  la    t1, guard
  lw    a5, 0(t1)               # still 0 unless the skipped store leaked
  add   a5, a5, s0
_pass:
  j     _pass

  .section .text.handler, "ax"   # own section: the link script may place it apart from _start
  .balign 256                   # some cores (Ibex) force a 256-byte-aligned trap vector
handler:
  csrr  a6, mcause
  csrr  a7, mepc
  csrr  s1, mtval
  csrr  s2, mstatus
  addi  s0, s0, 1
  addi  a7, a7, 4               # every trapping instruction above is 4 bytes
  li    s3, 11
  bne   a6, s3, 1f
  lw    s3, 0(a7)               # after an ecall: skip the next instruction if it is the guard store
  li    s4, 0x00532023          # sw t0, 0(t1)
  bne   s3, s4, 1f
  addi  a7, a7, 4
1:
  csrw  mepc, a7
  mret

  .data
  .balign 4
data:
  .word 0x11223344, 0x55667788
guard:
  .word 0
