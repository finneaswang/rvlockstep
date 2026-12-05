# Directed test touching every RV32I instruction once or more.
  .section .text.start
  .globl _start
_start:
  la   sp, __stack_top
  la   s0, data
  li   a0, 0x12345678
  li   a1, -7
  li   a2, 3
  add  t0, a0, a1
  sub  t1, a0, a1
  xor  t2, a0, a1
  or   t3, a0, a1
  and  t4, a0, a1
  sll  t5, a0, a2
  srl  t6, a1, a2
  sra  s1, a1, a2
  slt  s2, a1, a2
  sltu s3, a1, a2
  addi s4, a0, -2048
  xori s5, a0, 0x7ff
  ori  s6, a1, 0x0f0
  andi s7, a0, 0x0ff
  slli s8, a0, 31
  srli s9, a1, 1
  srai s10, a1, 1
  slti s11, a1, -6
  sltiu t0, a2, 4
  lui  t1, 0xfffff
  auipc t2, 0x10
  sw   a0, 0(s0)
  sh   a1, 4(s0)
  sb   a2, 7(s0)
  lw   t3, 0(s0)
  lh   t4, 4(s0)
  lhu  t5, 4(s0)
  lb   t6, 7(s0)
  lbu  s1, 3(s0)
  li   t0, 10
  li   t1, 0
loop:
  addi t1, t1, 3
  addi t0, t0, -1
  bne  t0, zero, loop
  beq  t1, t1, 1f
  li   t1, 0xbad
1:blt  a1, a2, 2f
  li   t1, 0xbad
2:bge  a2, a1, 3f
  li   t1, 0xbad
3:bltu a2, a1, 4f
  li   t1, 0xbad
4:bgeu a1, a2, 5f
  li   t1, 0xbad
5:jal  ra, func
  la   t0, func
  jalr ra, 0(t0)
  ebreak
func:
  addi a3, a3, 1
  ret
  .data
data: .space 16
