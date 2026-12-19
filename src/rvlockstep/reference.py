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

    def __init__(self, isa: str, mem: list[tuple[int, int]], start_pc: int, priv: str = "m",
                 mmio: list[tuple[int, int]] | None = None):
        """``mmio``: (base, size) device regions. Loads there return what the DUT read (see
        :meth:`push_mmio_load`); stores are accepted. Use it for timers, UARTs, tohost."""
        self.isa = isa
        self.mem = list(mem)
        self.mmio = list(mmio or [])
        regions = sorted(self.mem + self.mmio)
        for (b0, s0), (b1, _s1) in zip(regions, regions[1:]):
            if b0 + s0 > b1:  # Spike would abort() the whole process on an overlap
                raise ValueError(f"memory/MMIO regions overlap: {b0:#x}+{s0:#x} and {b1:#x}")
        self.symbols: dict[str, int] = {}
        self._s = Spike(isa, priv, mem, start_pc, self.mmio)

    @classmethod
    def from_elf(cls, path, isa: str, mem: list[tuple[int, int]], priv: str = "m",
                 start_pc: int | None = None, mmio: list[tuple[int, int]] | None = None) -> "SpikeRef":
        prog = load_elf(path)
        ref = cls(isa, mem, prog.entry if start_pc is None else start_pc, priv, mmio)
        ref.load_program(prog)
        ref.symbols = dict(prog.symbols)
        return ref

    def in_mmio(self, addr: int) -> bool:
        return any(base <= addr < base + size for base, size in self.mmio)

    def push_mmio_load(self, addr: int, value: int) -> None:
        self._s.push_mmio_load(addr, value)

    def mmio_pending(self) -> int:
        """DUT values pushed with :meth:`push_mmio_load` that no Spike load has used."""
        return self._s.mmio_pending()

    def mmio_clear(self) -> None:
        self._s.mmio_clear()

    def mmio_unreplayed(self) -> int:
        """Device loads Spike has made with no DUT value to return (it returned zeros)."""
        return self._s.mmio_unreplayed()

    def insn_at(self, pc: int) -> int:
        """Instruction word at ``pc`` as RVFI reports it (16 bits for a compressed one)."""
        try:
            lo = int.from_bytes(self._s.read_mem(pc, 2), "little")
        except IndexError:
            return 0
        if lo & 3 != 3:
            return lo
        try:
            return int.from_bytes(self._s.read_mem(pc, 4), "little")
        except IndexError:
            return lo

    def set_csr(self, num: int, value: int) -> None:
        """Write a CSR in Spike, e.g. to match a core's implementation-defined reset value."""
        self._s.set_csr(num, value)

    def set_mip(self, mask: int, value: int) -> None:
        """Drive interrupt-pending bits (MSIP=bit 3, MTIP=bit 7, MEIP=bit 11) as a device would."""
        self._s.set_mip(mask, value)

    def take_interrupt(self, mip_bits: int) -> RefStep:
        """Make Spike take the interrupt the DUT just took: raise ``mip_bits``, run one step
        (Spike enters the handler without retiring an instruction), then lower them again."""
        self._s.set_mip(mip_bits, mip_bits)
        try:
            return self.step()
        finally:
            self._s.set_mip(mip_bits, 0)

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
