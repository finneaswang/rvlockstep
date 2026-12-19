"""cocotb driver: sample RVFI every clock, step Spike once per retirement, compare."""
from __future__ import annotations

from dataclasses import dataclass

import cocotb
from cocotb.triggers import ReadOnly, RisingEdge
from cocotb.utils import get_sim_time

from collections.abc import Callable, Iterable

from .compare import VOLATILE_CSRS, Comparator, FieldDiff, LockstepMismatch, csr_read_number
from .reference import SpikeRef
from .rvfi import Retirement, RVFIMonitor

EBREAK = 0x00100073
C_EBREAK = 0x9002  # compressed form, emitted by gcc for rv32*c
MSTATUS, MIE = 0x300, 0x304


def is_load(insn: int) -> bool:
    """Integer loads, including c.lw and c.lwsp."""
    if insn & 3 == 3:
        return insn & 0x7F == 0x03
    return (insn >> 13) & 7 == 2 and insn & 3 in (0, 2)


@dataclass
class LockstepResult:
    retired: int
    cycles: int
    reason: str


class Lockstep:
    """Retirement-level lockstep between a DUT with RVFI and Spike.

    Usage inside a cocotb test::

        ref = SpikeRef.from_elf(elf, isa="rv32i", mem=[(0x8000_0000, 0x10000)])
        result = await Lockstep(dut, dut.clk, ref).run(max_instructions=100_000)

    Stopping: on ``ebreak``/``c.ebreak`` (``stop_on_ebreak``), when the DUT retires an
    instruction at ``stop_pc`` (an address, an ELF symbol name, or several), or on ``rvfi_halt``.

    Asynchronous interrupts: when the DUT enters a handler with ``rvfi_intr`` set and Spike is not
    already there, Spike is made to take the same interrupt. ``interrupts`` gives the mip bits to
    raise: an int (e.g. ``1 << 7`` for the machine timer) or a callable taking the
    :class:`Retirement` and returning them. Better, pass ``irq_lines``: a callable returning the
    DUT's interrupt lines as mip bits right now. Then an interrupt entry with no line raised fails
    (spurious interrupt), and a line that stays raised and enabled in Spike (mie, mstatus.MIE) for
    ``irq_latency`` retirements without the DUT taking it fails (lost interrupt). Without
    ``irq_lines`` neither is detectable; the DUT's word is taken.

    MMIO: for each load the DUT retires from a :class:`SpikeRef` ``mmio`` region, the value it read
    is handed to Spike. The step fails if Spike didn't use it, or loaded from a device with no value.

    ``volatile_csrs``: CSR numbers whose reads are copied from the DUT into Spike instead of
    compared (cycle/time/mip by default).

    ``on_trap(ret, ref, ref_step)`` runs after Spike takes a synchronous trap. Use it to apply the
    core's implementation-defined trap behaviour to Spike, e.g. a core that writes mtval = 0 on
    ``ebreak``: ``lambda ret, ref, s: s.mcause == 3 and ref.set_csr(0x343, 0)``.
    """

    def __init__(self, dut, clk, ref: SpikeRef, *, prefix: str = "rvfi_", nret: int = 1,
                 csrs: list[str] | None = None, signal_map: dict[str, str] | None = None,
                 history: int = 16, check_pc_wdata: bool = True, stop_on_ebreak: bool = True,
                 stop_pc: int | str | Iterable[int | str] | None = None, stop_on_halt: bool = True,
                 interrupts: int | Callable[[Retirement], int] | None = None,
                 irq_lines: Callable[[], int] | None = None, irq_latency: int = 64,
                 xret_pc_wdata: bool = True,
                 volatile_csrs: Iterable[int] = VOLATILE_CSRS,
                 on_trap: Callable[[Retirement, SpikeRef, object], None] | None = None,
                 stall_cycles: int = 10_000):
        self.ref = ref
        stops = [] if stop_pc is None else [stop_pc] if isinstance(stop_pc, (int, str)) else stop_pc
        self.stop_pcs = {ref.symbols[p] if isinstance(p, str) else p for p in stops}
        self.stop_on_halt = stop_on_halt
        self.interrupts = interrupts
        self.irq_lines = irq_lines
        self.irq_latency = irq_latency
        self._irq_waiting = 0
        self.volatile_csrs = frozenset(volatile_csrs)
        self.interrupts_taken = 0
        self.on_trap = on_trap
        # A pc_wdata-only mismatch waits for the next retirement: when the core takes an
        # interrupt right after an instruction, RVFI allows that instruction's pc_wdata to be the
        # handler address (riscv-formal's pc_fwd check skips it).
        self._deferred = None
        self.clk = clk
        self.monitor = RVFIMonitor(dut, clk, prefix=prefix, nret=nret, xlen=ref.xlen, csrs=csrs,
                                   signal_map=signal_map)
        self.comparator = Comparator(xlen=ref.xlen, history=history, check_pc_wdata=check_pc_wdata,
                                     csrs=csrs, disasm=ref.disasm, xret_pc_wdata=xret_pc_wdata)
        self._unreplayed = ref.mmio_unreplayed() if ref.mmio else 0
        self.stop_on_ebreak = stop_on_ebreak
        self.stall_cycles = stall_cycles
        self.log = dut._log

    def _fail(self, title, ret, ref_step, diffs):
        rep = self.comparator.report(ret, ref_step, diffs, title=title, ref_xregs=self.ref.xregs())
        raise LockstepMismatch(rep, diffs, ret)

    async def run(self, max_instructions: int | None = None) -> LockstepResult:
        expected_order = None
        cycles = idle = 0
        while True:
            await RisingEdge(self.clk)
            await ReadOnly()
            cycles += 1
            rets = self.monitor.sample(get_sim_time("ns"))
            idle = 0 if rets else idle + 1
            if idle >= self.stall_cycles:
                self._fail(f"DUT STOPPED RETIRING for {idle} cycles", None, None, [])
            for ret in rets:
                if expected_order is not None and ret.order != expected_order:
                    self._fail("RETIREMENT ORDER GAP", ret, None,
                               [FieldDiff("rvfi_order", str(ret.order), str(expected_order))])
                expected_order = ret.order + 1
                if self._deferred:
                    pret, rep, pdiffs = self._deferred
                    self._deferred = None
                    if not (ret.intr and ret.pc_rdata == pret.pc_wdata):
                        raise LockstepMismatch(rep, pdiffs, pret)
                if ret.intr and self.ref.pc != ret.pc_rdata:
                    self._enter_interrupt(ret)
                elif self.irq_lines:
                    self._check_lost_interrupt(ret)
                stop = ("ebreak" if self.stop_on_ebreak and ret.insn in (EBREAK, C_EBREAK) else
                        "stop_pc" if ret.pc_rdata in self.stop_pcs else None)
                if stop:
                    if self.ref.pc != ret.pc_rdata:
                        self._fail("DIVERGENCE", ret, None,
                                   [FieldDiff("pc_rdata", hex(ret.pc_rdata), hex(self.ref.pc))])
                    ref_insn = self.ref.insn_at(self.ref.pc)
                    if stop == "ebreak" and ref_insn not in (EBREAK, C_EBREAK):
                        self._fail("DIVERGENCE", ret, None,
                                   [FieldDiff("insn", f"0x{ret.insn:08x} (ebreak)", f"0x{ref_insn:08x}")])
                    self.log.info("rvlockstep: %s at 0x%x after %d matched retirements, %d cycles",
                                  stop, ret.pc_rdata, self.comparator.count, cycles)
                    return LockstepResult(self.comparator.count, cycles, stop)
                mmio = bool(self.ref.mmio)
                if mmio and ret.mem_rmask and is_load(ret.insn) and self.ref.in_mmio(ret.mem_addr):
                    self.ref.push_mmio_load(ret.mem_addr, ret.mem_rdata)
                ref_step = self.ref.step()
                if mmio:
                    self._check_mmio(ret, ref_step)
                if ref_step.trapped and self.on_trap:
                    self.on_trap(ret, self.ref, ref_step)
                csr = csr_read_number(ret.insn)
                if csr in self.volatile_csrs and ret.rd_addr and ret.rd_addr in ref_step.xreg_writes:
                    ref_step.xreg_writes[ret.rd_addr] = ret.rd_wdata
                    self.ref.set_xreg(ret.rd_addr, ret.rd_wdata)
                diffs = self.comparator.compare(ret, ref_step)
                if diffs:
                    rep = self.comparator.report(ret, ref_step, diffs, ref_xregs=self.ref.xregs())
                    if any(d.field != "pc_wdata" for d in diffs) or ret.halt:
                        raise LockstepMismatch(rep, diffs, ret)
                    self._deferred = (ret, rep, diffs)
                self.comparator.accept(ret, ref_step)
                done = ("halt" if self.stop_on_halt and ret.halt else "max_instructions"
                        if max_instructions and self.comparator.count >= max_instructions else None)
                if done:
                    if self._deferred:
                        _, rep, pdiffs = self._deferred
                        raise LockstepMismatch(rep, pdiffs, ret)
                    return LockstepResult(self.comparator.count, cycles, done)

    def _check_mmio(self, ret: Retirement, ref_step) -> None:
        pending, unreplayed = self.ref.mmio_pending(), self.ref.mmio_unreplayed()
        if pending:
            self.ref.mmio_clear()
            self._fail("MMIO VALUE NOT USED: the DUT loaded from a device region, Spike did not",
                       ret, ref_step, [FieldDiff("mmio load", f"0x{ret.mem_addr:x}", "none")])
        if unreplayed != self._unreplayed:
            self._unreplayed = unreplayed
            addr = min(ref_step.mem_read_bytes) if ref_step.mem_read_bytes else 0
            self._fail("SPIKE LOADED FROM A DEVICE REGION WITH NO VALUE FROM THE DUT", ret, ref_step,
                       [FieldDiff("mmio load", "none (or not a load)", f"0x{addr:x}")])

    def _irq_enabled(self, lines: int) -> int:
        if not self.ref.csr(MSTATUS) & 0x8:  # mstatus.MIE (machine mode)
            return 0
        return lines & self.ref.csr(MIE)

    def _check_lost_interrupt(self, ret: Retirement) -> None:
        if self._irq_enabled(self.irq_lines()):
            self._irq_waiting += 1
            if self._irq_waiting > self.irq_latency:
                self._fail(f"INTERRUPT NOT TAKEN: a line was raised and enabled for "
                           f"{self._irq_waiting} retirements", ret, None,
                           [FieldDiff("mip lines", f"{self.irq_lines():#x}", "interrupt expected")])
        else:
            self._irq_waiting = 0

    def _enter_interrupt(self, ret: Retirement) -> None:
        """The DUT is at the first instruction of a handler that Spike did not trap into."""
        self._irq_waiting = 0
        bits = self.interrupts(ret) if callable(self.interrupts) else self.interrupts
        if self.irq_lines is not None:
            lines = self.irq_lines()
            bits = lines if bits is None else bits & lines
            if not bits:
                self._fail("SPURIOUS INTERRUPT: the DUT entered a handler with no interrupt line raised",
                           ret, None, [FieldDiff("pc_rdata", hex(ret.pc_rdata), hex(self.ref.pc))])
        if not bits:
            self._fail("DUT TOOK AN INTERRUPT (pass interrupts= to Lockstep to follow it)", ret, None,
                       [FieldDiff("pc_rdata", hex(ret.pc_rdata), hex(self.ref.pc))])
        istep = self.ref.take_interrupt(bits)
        if not istep.trapped or self.ref.pc != ret.pc_rdata:
            cause = f"mcause={istep.mcause:#x}" if istep.trapped else "not taken (masked?)"
            self._fail("INTERRUPT ENTRY DIVERGES", ret, None,
                       [FieldDiff("handler pc", hex(ret.pc_rdata), f"{self.ref.pc:#x} ({cause})")])
        self.interrupts_taken += 1
        self.log.info("rvlockstep: interrupt (mip bits %#x, mcause %#x) entered at 0x%x",
                      bits, istep.mcause, ret.pc_rdata)
