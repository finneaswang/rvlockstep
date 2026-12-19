"""Per-retirement comparison of a DUT (RVFI view) against the reference, plus readable reports."""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass

from .reference import RefStep
from .rvfi import Retirement

CSR_NUMBERS = {
    "mstatus": 0x300, "misa": 0x301, "mie": 0x304, "mtvec": 0x305, "mscratch": 0x340,
    "mepc": 0x341, "mcause": 0x342, "mtval": 0x343, "mip": 0x344,
}

ABI = ["zero", "ra", "sp", "gp", "tp", "t0", "t1", "t2", "s0", "s1", "a0", "a1", "a2", "a3",
       "a4", "a5", "a6", "a7", "s2", "s3", "s4", "s5", "s6", "s7", "s8", "s9", "s10", "s11",
       "t3", "t4", "t5", "t6"]


@dataclass
class FieldDiff:
    field: str
    dut: str
    ref: str


class LockstepMismatch(AssertionError):
    """Raised when the DUT diverges from the reference model. str() is the full report."""

    def __init__(self, report: str, diffs: list[FieldDiff], retirement: Retirement | None):
        super().__init__(report)
        self.report = report
        self.diffs = diffs
        self.retirement = retirement


def _h(v: int, xlen: int) -> str:
    return f"0x{v:0{xlen // 4}x}"


# CSRs whose value Spike can't know (time, cycle counters, pending interrupts). When the DUT
# reads one, Lockstep copies the DUT's value into Spike instead of comparing it.
VOLATILE_CSRS = frozenset({0xC00, 0xC80, 0xC01, 0xC81, 0xB00, 0xB80, 0x344})


# xRET: some cores (Ibex) report pc+4 in rvfi_pc_wdata instead of the return address. With
# Comparator(xret_pc_wdata=False) their pc_wdata isn't checked; the return target is still
# checked by the next retirement's pc_rdata.
XRET = frozenset({0x30200073, 0x10200073})


def csr_read_number(insn: int) -> int | None:
    """CSR number if ``insn`` is a Zicsr instruction that writes rd != x0, else None."""
    if insn & 0x7F == 0x73 and (insn >> 12) & 0x7 not in (0, 4) and (insn >> 7) & 0x1F:
        return insn >> 20
    return None


def _bytes_str(b: dict[int, int]) -> str:
    if not b:
        return "none"
    lo = min(b)
    return f"{len(b)}B @0x{lo:x} = " + " ".join(f"{b[a]:02x}" for a in sorted(b))


class Comparator:
    def __init__(self, xlen: int = 32, history: int = 16, check_pc_wdata: bool = True,
                 csrs: list[str] | None = None, disasm=None, xret_pc_wdata: bool = True):
        self.xlen = xlen
        self.history: deque[tuple[Retirement, RefStep]] = deque(maxlen=history)
        self.check_pc_wdata = check_pc_wdata
        self.xret_pc_wdata = xret_pc_wdata
        self.csrs = csrs or []
        unknown = [n for n in self.csrs if n not in CSR_NUMBERS]
        if unknown:
            raise ValueError(f"unknown CSR name(s) {unknown}; known: {sorted(CSR_NUMBERS)}")
        self.disasm = disasm or (lambda insn: "")
        self.count = 0

    def compare(self, ret: Retirement, ref: RefStep) -> list[FieldDiff]:
        x = self.xlen
        d: list[FieldDiff] = []
        if ret.pc_rdata != ref.pc:
            d.append(FieldDiff("pc_rdata", _h(ret.pc_rdata, x), _h(ref.pc, x)))
        compressed = ref.insn & 3 != 3  # RVFI: upper 16 bits of a compressed insn are zero
        if ret.insn != ref.insn and not (compressed and ret.insn & 0xFFFF == ref.insn):
            d.append(FieldDiff("insn", f"0x{ret.insn:08x}", f"0x{ref.insn:08x}"))
        if ret.trap != ref.trapped:
            cause = f" (mcause={ref.mcause})" if ref.trapped else ""
            d.append(FieldDiff("trap", str(ret.trap), str(ref.trapped) + cause))
        if ret.rd_addr == 0 and ret.rd_wdata != 0:
            d.append(FieldDiff("rd_wdata x0", _h(ret.rd_wdata, x), "0 (RVFI requires 0 when rd is x0)"))
        if ret.trap and ref.trapped:
            # a trapped instruction must not write a register or memory
            if ret.rd_addr:
                d.append(FieldDiff("rd on trap", f"x{ret.rd_addr} <- {_h(ret.rd_wdata, x)}", "no write"))
            if ret.mem_wmask:
                d.append(FieldDiff("mem_write on trap", _bytes_str(ret.mem_write_bytes()), "none"))
        if not ref.trapped and not ret.trap:
            # destination register
            ref_rd = [(r, v) for r, v in ref.xreg_writes.items() if r != 0]
            dut_rd = (ret.rd_addr, ret.rd_wdata) if ret.rd_addr != 0 else None
            if ref_rd:
                r, v = ref_rd[0]
                if dut_rd is None:
                    d.append(FieldDiff("rd", "no write", f"x{r}({ABI[r]}) <- {_h(v, x)}"))
                elif dut_rd[0] != r:
                    d.append(FieldDiff("rd_addr", f"x{dut_rd[0]}", f"x{r}"))
                elif dut_rd[1] != v:
                    d.append(FieldDiff(f"rd_wdata x{r}({ABI[r]})", _h(dut_rd[1], x), _h(v, x)))
            elif dut_rd is not None:
                d.append(FieldDiff("rd", f"x{dut_rd[0]} <- {_h(dut_rd[1], x)}", "no write"))
            # next pc
            if (self.check_pc_wdata and ret.pc_wdata != ref.next_pc
                    and (self.xret_pc_wdata or ret.insn not in XRET)):
                d.append(FieldDiff("pc_wdata", _h(ret.pc_wdata, x), _h(ref.next_pc, x)))
            # memory
            dw, rw = ret.mem_write_bytes(), ref.mem_write_bytes
            if dw != rw:
                d.append(FieldDiff("mem_write", _bytes_str(dw), _bytes_str(rw)))
            if ref.mem_read_bytes and not ref.mem_read_bytes <= ret.mem_read_bytes():
                d.append(FieldDiff("mem_read_addr",
                                   f"0x{ret.mem_addr:x} mask={ret.mem_rmask:#x}",
                                   f"bytes @0x{min(ref.mem_read_bytes):x}+{len(ref.mem_read_bytes)}"))
            # CSRs the DUT reports, both directions
            for name in self.csrs:
                wmask, wdata = ret.csrs.get(name, (0, 0))
                num = CSR_NUMBERS[name]
                if not wmask:
                    if num in ref.csr_writes:
                        d.append(FieldDiff(f"csr {name}", "no write", _h(ref.csr_writes[num], x)))
                    continue
                if num not in ref.csr_writes:
                    d.append(FieldDiff(f"csr {name}", _h(wdata, x), "no write"))
                elif (ref.csr_writes[num] & wmask) != (wdata & wmask):
                    d.append(FieldDiff(f"csr {name}", _h(wdata & wmask, x),
                                       _h(ref.csr_writes[num] & wmask, x)))
        return d

    def check(self, ret: Retirement, ref: RefStep) -> None:
        diffs = self.compare(ret, ref)
        if diffs:
            raise LockstepMismatch(self.report(ret, ref, diffs), diffs, ret)
        self.accept(ret, ref)

    def accept(self, ret: Retirement, ref: RefStep) -> None:
        self.history.append((ret, ref))
        self.count += 1

    def _effect(self, ret: Retirement, ref=None) -> str:
        parts = []
        if ret.rd_addr:
            parts.append(f"x{ret.rd_addr}={_h(ret.rd_wdata, self.xlen)}")
        wb = ret.mem_write_bytes()
        if wb:
            parts.append("st " + _bytes_str(wb))
        # Some cores (Ibex) set rvfi_mem_rmask on every non-store; only show a load when
        # the reference also read memory.
        if ret.mem_rmask and (ref is None or ref.mem_read_bytes):
            parts.append(f"ld @0x{ret.mem_addr:x}")
        if ret.trap:
            parts.append("TRAP")
        return ", ".join(parts)

    def report(self, ret: Retirement | None, ref: RefStep | None, diffs: list[FieldDiff],
               title: str = "DIVERGENCE", ref_xregs: list[int] | None = None) -> str:
        x = self.xlen
        lines = []
        when = f", sim time {ret.time_ns:.0f} ns" if ret and ret.time_ns is not None else ""
        idx = f" at retirement #{self.count}" + (f" (rvfi_order={ret.order})" if ret else "")
        lines.append(f"rvlockstep: {title}{idx}{when}")
        if ret is not None:
            lines.append(f"  instruction: pc={_h(ret.pc_rdata, x)} insn=0x{ret.insn:08x}  "
                         f"{self.disasm(ret.insn)}")
            if ref is not None and ref.insn != ret.insn:
                lines.append(f"  Spike expected: pc={_h(ref.pc, x)} insn=0x{ref.insn:08x}  {ref.disasm}")
        if diffs:
            lines.append("  mismatches:")
            w = max(len(f.field) for f in diffs)
            for f in diffs:
                lines.append(f"    {f.field:<{w}}  DUT={f.dut}  Spike={f.ref}")
        if self.history:
            lines.append(f"  last {len(self.history)} retirements before it (all matched Spike):")
            for r, s in self.history:
                lines.append(f"    #{r.order:<6} {_h(r.pc_rdata, x)}  {s.disasm:<28} {self._effect(r, s)}")
        if ref_xregs:
            regs = [f"{ABI[i]}={_h(v, x)}" for i, v in enumerate(ref_xregs) if v and i]
            lines.append("  Spike non-zero GPRs now: " + " ".join(regs))
        return "\n".join(lines)
