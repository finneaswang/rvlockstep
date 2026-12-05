"""RVFI retirement records and a cocotb monitor that reads them from a DUT.

Follows the riscv-formal RVFI signal naming (rvfi_valid, rvfi_order, rvfi_insn, ...).
Supports NRET > 1: each signal is NRET channels packed LSB-first, as in riscv-formal.
"""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Retirement:
    order: int
    insn: int
    pc_rdata: int
    pc_wdata: int
    trap: bool = False
    halt: bool = False
    intr: bool = False
    rd_addr: int = 0
    rd_wdata: int = 0
    mem_addr: int = 0
    mem_rmask: int = 0
    mem_wmask: int = 0
    mem_rdata: int = 0
    mem_wdata: int = 0
    csrs: dict[str, tuple[int, int]] = field(default_factory=dict)  # name -> (wmask, wdata)
    time_ns: float | None = None
    channel: int = 0

    def mem_write_bytes(self) -> dict[int, int]:
        return {self.mem_addr + i: (self.mem_wdata >> (8 * i)) & 0xFF
                for i in range(self.mem_wmask.bit_length()) if (self.mem_wmask >> i) & 1}

    def mem_read_bytes(self) -> set[int]:
        return {self.mem_addr + i for i in range(self.mem_rmask.bit_length())
                if (self.mem_rmask >> i) & 1}


_FIELDS = {
    # name: (width_xlen_multiple or fixed width, attr)
    "order": (64, "order"),
    "insn": (32, "insn"),
    "trap": (1, "trap"),
    "halt": (1, "halt"),
    "intr": (1, "intr"),
    "rd_addr": (5, "rd_addr"),
    "rd_wdata": ("X", "rd_wdata"),
    "pc_rdata": ("X", "pc_rdata"),
    "pc_wdata": ("X", "pc_wdata"),
    "mem_addr": ("X", "mem_addr"),
    "mem_rmask": ("X/8", "mem_rmask"),
    "mem_wmask": ("X/8", "mem_wmask"),
    "mem_rdata": ("X", "mem_rdata"),
    "mem_wdata": ("X", "mem_wdata"),
}


class RVFIMonitor:
    """Samples RVFI on every rising clock edge and yields Retirement objects in rvfi_order.

    Parameters
    ----------
    dut: cocotb handle of the module that has the rvfi_* signals
    clk: clock handle
    prefix: signal prefix (default "rvfi_")
    nret: retirement channels per cycle
    xlen: 32 or 64
    csrs: CSR names to sample, e.g. ["mstatus"] reads rvfi_csr_mstatus_{wmask,wdata}
    signal_map: optional overrides {"rd_wdata": "my_wb_data", ...}
    """

    def __init__(self, dut, clk, prefix: str = "rvfi_", nret: int = 1, xlen: int = 32,
                 csrs: list[str] | None = None, signal_map: dict[str, str] | None = None):
        self.dut, self.clk, self.prefix, self.nret, self.xlen = dut, clk, prefix, nret, xlen
        self.csrs = csrs or []
        self.signal_map = signal_map or {}
        self._sig = {}
        for name in ["valid", *_FIELDS]:
            self._sig[name] = self._lookup(name, required=name in ("valid", "order", "insn", "pc_rdata"))
        for c in self.csrs:
            self._sig[f"csr_{c}_wmask"] = self._lookup(f"csr_{c}_wmask", required=True)
            self._sig[f"csr_{c}_wdata"] = self._lookup(f"csr_{c}_wdata", required=True)

    def _lookup(self, name: str, required: bool):
        full = self.signal_map.get(name, self.prefix + name)
        h = getattr(self.dut, full, None) if not full.count(".") else self._path(full)
        if h is None and required:
            raise AttributeError(f"RVFI signal {full!r} not found on {self.dut._name}")
        return h

    def _path(self, dotted: str):
        h = self.dut
        for part in dotted.split("."):
            h = getattr(h, part, None)
            if h is None:
                return None
        return h

    def _width(self, spec) -> int:
        if spec == "X":
            return self.xlen
        if spec == "X/8":
            return self.xlen // 8
        return spec

    @staticmethod
    def _slice(value: int, ch: int, width: int) -> int:
        return (value >> (ch * width)) & ((1 << width) - 1)

    def sample(self, time_ns: float | None = None) -> list[Retirement]:
        """Read current RVFI values (call in ReadOnly phase). Returns retirements this cycle."""
        valid = int(self._sig["valid"].value)
        out = []
        raw = {}
        for ch in range(self.nret):
            if not (valid >> ch) & 1:
                continue
            kw = {}
            for name, (spec, attr) in _FIELDS.items():
                h = self._sig[name]
                if h is None:
                    continue
                if name not in raw:
                    raw[name] = int(h.value)
                kw[attr] = self._slice(raw[name], ch, self._width(spec))
            for attr in ("trap", "halt", "intr"):
                if attr in kw:
                    kw[attr] = bool(kw[attr])
            csrs = {}
            for c in self.csrs:
                wm = self._slice(int(self._sig[f"csr_{c}_wmask"].value), ch, self.xlen)
                wd = self._slice(int(self._sig[f"csr_{c}_wdata"].value), ch, self.xlen)
                csrs[c] = (wm, wd)
            kw.setdefault("pc_wdata", 0)
            out.append(Retirement(csrs=csrs, time_ns=time_ns, channel=ch, **kw))
        out.sort(key=lambda r: r.order)
        return out
