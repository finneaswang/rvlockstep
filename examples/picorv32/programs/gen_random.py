"""Generate a random RV32I instruction stream (riscv-dv style, much simpler).

x1..x9 and x11..x31 are random-data registers; x10 (a0) is reserved as the base of a
256-byte data window so loads and stores always land in RAM.

With --imc the window base is x2 (sp) instead, so that loads/stores can be compressed to
c.lwsp/c.swsp, and the M-extension ops are mixed in. Assemble that output with -march=rv32imc
and the assembler picks compressed encodings wherever they fit.
"""
import random
import sys

M = ["mul", "mulh", "mulhsu", "mulhu", "div", "divu", "rem", "remu"]
R = ["add", "sub", "xor", "or", "and", "sll", "srl", "sra", "slt", "sltu"]
I = ["addi", "xori", "ori", "andi", "slti", "sltiu"]
SH = ["slli", "srli", "srai"]
BR = ["beq", "bne", "blt", "bge", "bltu", "bgeu"]
LD = [("lw", 4), ("lh", 2), ("lhu", 2), ("lb", 1), ("lbu", 1)]
ST = [("sw", 4), ("sh", 2), ("sb", 1)]


def main(seed: int, n: int, out: str, imc: bool = False):
    base = 2 if imc else 10
    REGS = [r for r in range(1, 32) if r != base]
    rops = R + M if imc else R

    def reg(rng):
        return f"x{rng.choice(REGS)}"

    rng = random.Random(seed)
    lines = ["  .section .text.start", "  .globl _start", "_start:", f"  la x{base}, window"]
    for r in REGS:  # seed registers with interesting values (incl. MSB set)
        v = rng.choice([0, 1, -1, 0x7FFFFFFF, -0x80000000, rng.getrandbits(32)])
        lines.append(f"  li x{r}, {v & 0xFFFFFFFF:#x}")
    label = 0
    for _ in range(n):
        k = rng.random()
        if k < 0.35:
            lines.append(f"  {rng.choice(rops)} {reg(rng)}, {reg(rng)}, {reg(rng)}")
        elif k < 0.55:
            lines.append(f"  {rng.choice(I)} {reg(rng)}, {reg(rng)}, {rng.randint(-2048, 2047)}")
        elif k < 0.62:
            lines.append(f"  {rng.choice(SH)} {reg(rng)}, {reg(rng)}, {rng.randint(0, 31)}")
        elif k < 0.67:
            lines.append(f"  lui {reg(rng)}, {rng.getrandbits(20):#x}")
        elif k < 0.70:
            lines.append(f"  auipc {reg(rng)}, {rng.getrandbits(20):#x}")
        elif k < 0.80:
            op, sz = rng.choice(LD)
            lines.append(f"  {op} {reg(rng)}, {rng.randrange(0, 256, sz)}(x{base})")
        elif k < 0.90:
            op, sz = rng.choice(ST)
            lines.append(f"  {op} {reg(rng)}, {rng.randrange(0, 256, sz)}(x{base})")
        else:  # short forward branch over 1-3 instructions
            label += 1
            lines.append(f"  {rng.choice(BR)} {reg(rng)}, {reg(rng)}, L{label}")
            for _ in range(rng.randint(1, 3)):
                lines.append(f"  addi {reg(rng)}, {reg(rng)}, {rng.randint(-100, 100)}")
            lines.append(f"L{label}:")
    lines += ["  ebreak", "  .data", "  .balign 4", "window: .space 256"]
    open(out, "w").write("\n".join(lines) + "\n")


if __name__ == "__main__":
    main(int(sys.argv[1]), int(sys.argv[2]), sys.argv[3], imc="--imc" in sys.argv[4:])
