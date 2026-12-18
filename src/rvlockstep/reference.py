"""Reference model wrapper around Spike."""
from __future__ import annotations

from dataclasses import dataclass, field

from ._spike import Spike
from .elf import Program, load_elf


@dataclass
class RefStep:
    pc: int
    insn: int
    next_pc: int
    trapped: bool
    mcause: int
    xreg_writes: dict[int, int]
    csr_writes: dict[int, int]
    mem_read_bytes: set[int]
    mem_write_bytes: dict[int, int]
    disasm: str = ""


class SpikeRef:
    """Spike configured as a lockstep reference.

    >>> ref = SpikeRef.from_elf("prog.elf", isa="rv32i", mem=[(0x8000_0000, 0x10000)])
    >>> step = ref.step()
    """

    def __init__(self, isa: str, mem: list[tuple[int, int]], start_pc: int, priv: str = "m"):
        self.isa = isa
        self.mem = mem
        self._s = Spike(isa, priv, mem, start_pc)

    @classmethod
    def from_elf(cls, path, isa: str, mem: list[tuple[int, int]], priv: str = "m",
                 start_pc: int | None = None) -> "SpikeRef":
        prog = load_elf(path)
        ref = cls(isa, mem, prog.entry if start_pc is None else start_pc, priv)
        ref.load_program(prog)
        return ref

    def load_program(self, prog: Program) -> None:
        for seg in prog.segments:
            self._s.write_mem(seg.addr, seg.data)

    def write_mem(self, addr: int, data: bytes) -> None:
        self._s.write_mem(addr, data)

    def read_mem(self, addr: int, n: int) -> bytes:
        return self._s.read_mem(addr, n)

    def step(self) -> RefStep:
        r = self._s.step()
        wbytes: dict[int, int] = {}
        for addr, val, size in r.mem_writes:
            for k in range(size):
                wbytes[addr + k] = (val >> (8 * k)) & 0xFF
        rbytes = {addr + k for addr, _v, size in r.mem_reads for k in range(size)}
        # Spike fetches 32 bits; a compressed instruction is only the low half (RVFI convention).
        insn = r.insn if (r.insn & 3) == 3 else r.insn & 0xFFFF
        return RefStep(r.pc, insn, r.next_pc, r.trapped, r.mcause, dict(r.xreg_writes),
                       dict(r.csr_writes), rbytes, wbytes, self._s.disasm(insn))

    @property
    def pc(self) -> int:
        return self._s.get_pc()

    @pc.setter
    def pc(self, v: int) -> None:
        self._s.set_pc(v)

    def xreg(self, i: int) -> int:
        return self._s.get_xreg(i)

    def set_xreg(self, i: int, v: int) -> None:
        self._s.set_xreg(i, v)

    def xregs(self) -> list[int]:
        return list(self._s.get_xregs())

    def csr(self, num: int) -> int:
        return self._s.get_csr(num)

    def disasm(self, insn: int) -> str:
        return self._s.disasm(insn)

    @property
    def xlen(self) -> int:
        return self._s.xlen()
