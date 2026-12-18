"""cocotb driver: sample RVFI every clock, step Spike once per retirement, compare."""
from __future__ import annotations

from dataclasses import dataclass

import cocotb
from cocotb.triggers import ReadOnly, RisingEdge
from cocotb.utils import get_sim_time

from .compare import Comparator, FieldDiff, LockstepMismatch
from .reference import SpikeRef
from .rvfi import RVFIMonitor

EBREAK = 0x00100073
C_EBREAK = 0x9002  # compressed form, emitted by gcc for rv32*c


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
    """

    def __init__(self, dut, clk, ref: SpikeRef, *, prefix: str = "rvfi_", nret: int = 1,
                 csrs: list[str] | None = None, signal_map: dict[str, str] | None = None,
                 history: int = 16, check_pc_wdata: bool = True, stop_on_ebreak: bool = True,
                 stall_cycles: int = 10_000):
        self.ref = ref
        self.clk = clk
        self.monitor = RVFIMonitor(dut, clk, prefix=prefix, nret=nret, xlen=ref.xlen, csrs=csrs,
                                   signal_map=signal_map)
        self.comparator = Comparator(xlen=ref.xlen, history=history, check_pc_wdata=check_pc_wdata,
                                     csrs=csrs, disasm=ref.disasm)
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
                if self.stop_on_ebreak and ret.insn in (EBREAK, C_EBREAK):
                    if self.ref.pc != ret.pc_rdata:
                        self._fail("DIVERGENCE", ret, None,
                                   [FieldDiff("pc_rdata", hex(ret.pc_rdata), hex(self.ref.pc))])
                    self.log.info("rvlockstep: ebreak at 0x%x after %d matched retirements, %d cycles",
                                  ret.pc_rdata, self.comparator.count, cycles)
                    return LockstepResult(self.comparator.count, cycles, "ebreak")
                ref_step = self.ref.step()
                try:
                    self.comparator.check(ret, ref_step)
                except LockstepMismatch as e:
                    rep = self.comparator.report(ret, ref_step, e.diffs, ref_xregs=self.ref.xregs())
                    raise LockstepMismatch(rep, e.diffs, ret) from None
                if max_instructions and self.comparator.count >= max_instructions:
                    return LockstepResult(self.comparator.count, cycles, "max_instructions")
