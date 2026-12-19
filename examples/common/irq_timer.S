# Machine timer interrupts taken at points chosen by the testbench (an irq line driven by
# cocotb, as on Ibex's irq_timer_i). The main loop keeps computing; the handler counts entries
# and reads mcause/mepc/mip. Ends at _pass after IRQ_COUNT interrupts.
  .option norvc
  .section .text.start
  .globl _start
_start:
  la    t0, vectors
  ori   t0, t0, 1               # vectored mode: interrupt n jumps to vectors + 4*n
  csrw  mtvec, t0
  li    s0, 0                   # interrupts seen
  li    s1, 0x12345678          # running hash
  li    t0, 0x80                # mie.MTIE
  csrw  mie, t0
  csrsi mstatus, 0x8            # mstatus.MIE
loop:
  slli  t1, s1, 5
  xor   s1, s1, t1
  srli  t1, s1, 7
  xor   s1, s1, t1
  addi  s2, s2, 1
  li    t2, 4
  blt   s0, t2, loop
  csrci mstatus, 0x8
_pass:
  j     _pass

  .section .text.handler, "ax"   # own section: the link script may place it apart from _start
  .balign 256
vectors:
  .rept 32
  j     handler
  .endr
handler:
  csrr  a0, mcause
  csrr  a1, mepc
  csrr  a2, mip
  addi  s0, s0, 1
  xor   s1, s1, a1
  mret
