"""Lockstep.run driven without a simulator: a scripted RVFI monitor and the real Spike binding.

The "DUT" retirements are produced by a second Spike instance running the same program, then
edited to model a faulty core.
"""
import asyncio
import logging
from dataclasses import replace

import pytest

pytest.importorskip("cocotb")
from rvlockstep import LockstepMismatch, Retirement, SpikeRef  # noqa: E402
from rvlockstep import lockstep as ls_mod  # noqa: E402

RAM = (0x8000_0000, 0x1_0000)
NOP, EBREAK = 0x00000013, 0x00100073
ADDI_X1 = 0x00100093          # addi x1, x0, 1
ADDI_X2 = 0x00208113          # addi x2, x1, 2


def make_ref(words, **kw):
    ref = SpikeRef("rv32im_zicsr", [RAM], RAM[0], **kw)
    ref.write_mem(RAM[0], b"".join(w.to_bytes(4, "little") for w in words))
    return ref


def golden(words, n, **kw):
    """Retirements of a correct core: what Spike itself does for n instructions."""
    ref, out = make_ref(words, **kw), []
    for i in range(n):
        s = ref.step()
        rd, val = next(iter(s.xreg_writes.items()), (0, 0))
        out.append(Retirement(order=i, insn=s.insn, pc_rdata=s.pc, pc_wdata=s.next_pc, trap=s.trapped,
                              rd_addr=rd, rd_wdata=val))
    return out


class _Now:  # awaitable that completes immediately (stands in for cocotb triggers)
    def __await__(self):
        return iter(())


@pytest.fixture(autouse=True)
def no_sim(monkeypatch):
    monkeypatch.setattr(ls_mod, "RisingEdge", lambda clk: _Now())
    monkeypatch.setattr(ls_mod, "ReadOnly", lambda: _Now())
    monkeypatch.setattr(ls_mod, "get_sim_time", lambda unit="ns": 0)


class FakeDut:
    _log = logging.getLogger("fake-dut")


def run(ref, rets, **kw):
    """One retirement per cycle, then idle cycles."""
    script = iter([[r] for r in rets])

    class Mon:
        def __init__(self, *a, **k):
            pass

        def sample(self, t):
            return next(script, [])

    orig = ls_mod.RVFIMonitor
    ls_mod.RVFIMonitor = Mon
    try:
        lk = ls_mod.Lockstep(FakeDut(), None, ref, stall_cycles=5, **kw)
    finally:
        ls_mod.RVFIMonitor = orig
    return asyncio.run(lk.run()), lk


def test_clean_run_stops_at_ebreak():
    words = [ADDI_X1, ADDI_X2, EBREAK]
    res, _ = run(make_ref(words), golden(words, 3))
    assert (res.reason, res.retired) == ("ebreak", 2)


def test_ebreak_claimed_where_spike_has_another_instruction():
    words = [ADDI_X1, ADDI_X2, EBREAK]
    rets = golden(words, 2)
    rets[1] = replace(rets[1], insn=EBREAK, rd_addr=0, rd_wdata=0)
    with pytest.raises(LockstepMismatch, match="DIVERGENCE"):
        run(make_ref(words), rets)


def test_wrong_rd_value():
    words = [ADDI_X1, ADDI_X2, EBREAK]
    rets = golden(words, 3)
    rets[1] = replace(rets[1], rd_wdata=4)
    with pytest.raises(LockstepMismatch, match="rd_wdata"):
        run(make_ref(words), rets)


def test_order_gap():
    words = [ADDI_X1, ADDI_X2, EBREAK]
    rets = golden(words, 3)
    rets[1] = replace(rets[1], order=5)
    with pytest.raises(LockstepMismatch, match="ORDER GAP"):
        run(make_ref(words), rets)


def test_wrong_pc_wdata_without_interrupt_fails_one_retirement_later():
    words = [ADDI_X1, ADDI_X2, EBREAK]
    rets = golden(words, 3)
    rets[0] = replace(rets[0], pc_wdata=RAM[0] + 0x40)
    with pytest.raises(LockstepMismatch, match="pc_wdata"):
        run(make_ref(words), rets)


def test_stall_is_reported():
    words = [ADDI_X1, ADDI_X2, EBREAK]
    with pytest.raises(LockstepMismatch, match="STOPPED RETIRING"):
        run(make_ref(words), golden(words, 2))


def _irq_ref(words):
    ref = make_ref(words)
    ref.set_csr(0x305, RAM[0] + 0x40)   # mtvec
    ref.set_csr(0x304, 0x80)            # mie.MTIE
    ref.set_csr(0x300, 0x8)             # mstatus.MIE
    return ref


def test_interrupt_followed_when_line_is_high():
    words = [NOP] * 18 + [EBREAK]          # handler at +0x40: nop, nop, ebreak at +0x48
    rets = golden(words, 3)
    # the DUT takes the timer interrupt after three instructions
    rets.append(Retirement(order=3, insn=NOP, pc_rdata=RAM[0] + 0x40, pc_wdata=RAM[0] + 0x44, intr=True))
    rets.append(Retirement(order=4, insn=NOP, pc_rdata=RAM[0] + 0x44, pc_wdata=RAM[0] + 0x48))
    rets.append(Retirement(order=5, insn=EBREAK, pc_rdata=RAM[0] + 0x48, pc_wdata=RAM[0] + 0x48))
    ref = _irq_ref(words)
    res, lk = run(ref, rets, irq_lines=lambda: 0x80)
    assert (res.reason, lk.interrupts_taken) == ("ebreak", 1)
    assert ref.csr(0x342) == 0x8000_0007 and ref.csr(0x341) == RAM[0] + 0xC   # mcause, mepc


def test_spurious_interrupt():
    words = [NOP] * 16 + [EBREAK]
    rets = golden(words, 2)
    rets.append(Retirement(order=2, insn=NOP, pc_rdata=RAM[0] + 0x40, pc_wdata=RAM[0] + 0x44, intr=True))
    with pytest.raises(LockstepMismatch, match="SPURIOUS INTERRUPT"):
        run(_irq_ref(words), rets, irq_lines=lambda: 0)


def test_lost_interrupt():
    words = [NOP] * 40 + [EBREAK]
    with pytest.raises(LockstepMismatch, match="INTERRUPT NOT TAKEN"):
        run(_irq_ref(words), golden(words, 30), irq_lines=lambda: 0x80, irq_latency=10)


def test_interrupt_without_line_information_fails_loudly():
    words = [NOP] * 16 + [EBREAK]
    rets = golden(words, 2)
    rets.append(Retirement(order=2, insn=NOP, pc_rdata=RAM[0] + 0x40, pc_wdata=RAM[0] + 0x44, intr=True))
    with pytest.raises(LockstepMismatch, match="DUT TOOK AN INTERRUPT"):
        run(_irq_ref(words), rets)


MMIO = (0x0200_0000, 0x1000)
LUI_X6 = 0x02000337             # lui x6, 0x2000
LW_X5 = 0x00432283              # lw  x5, 4(x6)


def test_mmio_load_replayed():
    words = [LUI_X6, LW_X5, EBREAK]
    rets = golden(words, 1, mmio=[MMIO])
    rets.append(Retirement(order=1, insn=LW_X5, pc_rdata=RAM[0] + 4, pc_wdata=RAM[0] + 8, rd_addr=5,
                           rd_wdata=0x1234, mem_addr=0x0200_0004, mem_rmask=0xF, mem_rdata=0x1234))
    rets.append(Retirement(order=2, insn=EBREAK, pc_rdata=RAM[0] + 8, pc_wdata=RAM[0] + 8))
    res, _ = run(make_ref(words, mmio=[MMIO]), rets)
    assert res.retired == 2


def test_mmio_load_without_dut_value():
    words = [LUI_X6, LW_X5, EBREAK]
    rets = golden(words, 1, mmio=[MMIO])
    rets.append(Retirement(order=1, insn=LW_X5, pc_rdata=RAM[0] + 4, pc_wdata=RAM[0] + 8, rd_addr=5,
                           rd_wdata=0))   # DUT reported no read
    with pytest.raises(LockstepMismatch, match="NO VALUE FROM THE DUT"):
        run(make_ref(words, mmio=[MMIO]), rets)


def test_overlapping_regions_rejected():
    with pytest.raises(ValueError, match="overlap"):
        SpikeRef("rv32i", [RAM], RAM[0], mmio=[(RAM[0] + 0x100, 0x100)])
