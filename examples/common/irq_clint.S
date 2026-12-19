# Machine timer interrupts from a memory-mapped CLINT (mtime at 0x0200bff8, mtimecmp at
# 0x02004000), as on cores that integrate their own timer. Spike sees the CLINT as an MMIO
# replay region: it gets the values the DUT read. Ends at _pass after 4 interrupts.
  .option norvc
  .section .text.start
  .globl _start
_start:
  la    t0, handler
  csrw  mtvec, t0
  li    s0, 0
  li    s1, 0x2468ace0
  li    s3, 0x02004000          # mtimecmp
  li    s4, 0x0200bff8          # mtime
  call  arm
  li    t0, 0x80
  csrw  mie, t0
  csrsi mstatus, 0x8
loop:
  slli  t1, s1, 3
  xor   s1, s1, t1
  srli  t1, s1, 11
  xor   s1, s1, t1
  addi  s2, s2, 1
  li    t2, 4
  blt   s0, t2, loop
  csrci mstatus, 0x8
_pass:
  j     _pass

arm:                            # mtimecmp = mtime + 300
  lw    t0, 0(s4)
  addi  t0, t0, 300
  li    t1, -1
  sw    t1, 4(s3)
  sw    t0, 0(s3)
  sw    zero, 4(s3)
  ret

  .balign 4
handler:
  csrr  a0, mcause
  csrr  a1, mepc
  addi  s0, s0, 1
  xor   s1, s1, a1
  mv    s5, ra
  call  arm
  mv    ra, s5
  mret
