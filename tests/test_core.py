"""Simulator-free tests: Spike reference, comparator, RVFI channel unpacking."""
import shutil
import subprocess
from pathlib import Path

import pytest

from rvlockstep import Comparator, LockstepMismatch, RVFIMonitor, Retirement, SpikeRef

ROOT = Path(__file__).resolve().parents[1]
PROGS = ROOT / "examples" / "picorv32" / "programs"
RAM = (0x8000_0000, 0x1_0000)
GCC = shutil.which("riscv64-unknown-elf-gcc")


@pytest.fixture(scope="module")
def basic_elf(tmp_path_factory):
    if not GCC:
        pytest.skip("riscv64-unknown-elf-gcc not found")
    out = tmp_path_factory.mktemp("prog") / "basic.elf"
    subprocess.run([GCC, "-march=rv32i", "-mabi=ilp32", "-nostdlib", "-Wl,-z,max-page-size=16",
                    "-Wl,--no-warn-rwx-segments", "-T", str(PROGS / "link.ld"),
                    str(PROGS / "basic.S"), "-o", str(out)], check=True)
    return out


def run_to_ebreak(ref, limit=10_000):
    steps = []
    for _ in range(limit):
        s = ref.step()
        steps.append(s)
        if s.trapped:
            return steps
    raise AssertionError("no ebreak")


def test_spike_runs_basic_program(basic_elf):
    ref = SpikeRef.from_elf(basic_elf, isa="rv32i", mem=[RAM])
    steps = run_to_ebreak(ref)
    assert steps[-1].mcause == 3            # breakpoint
    assert steps[-1].disasm.startswith("ebreak")
    assert ref.xreg(13) == 2                # func called twice (a3)
    assert ref.xreg(6) == 30                # 10 loop iterations * 3, no branch fell through
    assert ref.xlen == 32
    sw = next(s for s in steps if s.disasm.startswith("sw"))
    assert list(sw.mem_write_bytes.values()) == [0x78, 0x56, 0x34, 0x12]


def _ret_from(step, **override):
    rd = next(iter(step.xreg_writes.items()), (0, 0))
    wb = step.mem_write_bytes
    addr = min(wb) & ~3 if wb else 0
    mask = sum(1 << (a - addr) for a in wb)
    wdata = sum(v << (8 * (a - addr)) for a, v in wb.items())
    kw = dict(order=0, insn=step.insn, pc_rdata=step.pc, pc_wdata=step.next_pc, rd_addr=rd[0],
              rd_wdata=rd[1], mem_addr=addr, mem_wmask=mask, mem_wdata=wdata)
    if step.mem_read_bytes:
        kw.update(mem_addr=min(step.mem_read_bytes) & ~3, mem_rmask=0xF)
    kw.update(override)
    return Retirement(**kw)


def test_comparator_accepts_faithful_dut(basic_elf):
    ref = SpikeRef.from_elf(basic_elf, isa="rv32i", mem=[RAM])
    cmp = Comparator(xlen=32, disasm=ref.disasm)
    for i, s in enumerate(run_to_ebreak(ref)[:-1]):
        cmp.check(_ret_from(s, order=i), s)
    assert cmp.count > 70


def test_comparator_flags_wrong_rd_and_store(basic_elf):
    ref = SpikeRef.from_elf(basic_elf, isa="rv32i", mem=[RAM])
    steps = run_to_ebreak(ref)
    cmp = Comparator(xlen=32, disasm=ref.disasm)
    alu = next(s for s in steps if s.xreg_writes)
    bad = _ret_from(alu, rd_wdata=next(iter(alu.xreg_writes.values())) ^ 1)
    with pytest.raises(LockstepMismatch) as e:
        cmp.check(bad, alu)
    assert "rd_wdata" in e.value.report and "DUT=" in e.value.report
    st = next(s for s in steps if s.mem_write_bytes)
    assert [d.field for d in cmp.compare(_ret_from(st, mem_wmask=0), st)] == ["mem_write"]
    assert [d.field for d in cmp.compare(_ret_from(st, pc_wdata=st.pc), st)] == ["pc_wdata"]


def test_comparator_csr_check():
    from rvlockstep.reference import RefStep
    ref = RefStep(pc=0, insn=0x30529073, next_pc=4, trapped=False, mcause=0, xreg_writes={},
                  csr_writes={0x305: 0x100}, mem_read_bytes=set(), mem_write_bytes={})
    cmp = Comparator(xlen=32, csrs=["mtvec"])
    ok = Retirement(order=0, insn=ref.insn, pc_rdata=0, pc_wdata=4, csrs={"mtvec": (0xFFFFFFFF, 0x100)})
    bad = Retirement(order=0, insn=ref.insn, pc_rdata=0, pc_wdata=4, csrs={"mtvec": (0xFFFFFFFF, 0x104)})
    assert cmp.compare(ok, ref) == []
    assert [d.field for d in cmp.compare(bad, ref)] == ["csr mtvec"]


class _Sig:
    def __init__(self, v):
        self.value = v


class _FakeDut:
    _name = "fake"

    def __init__(self, **sigs):
        for k, v in sigs.items():
            setattr(self, k, _Sig(v))


def test_rvfi_monitor_unpacks_two_channels_in_order():
    # channel 0 retires order 8, channel 1 retires order 7 (out of slot order on purpose)
    dut = _FakeDut(
        rvfi_valid=0b11,
        rvfi_order=(7 << 64) | 8,
        rvfi_insn=(0x00000013 << 32) | 0x00100093,
        rvfi_pc_rdata=(0x80000000 << 32) | 0x80000004,
        rvfi_pc_wdata=(0x80000004 << 32) | 0x80000008,
        rvfi_rd_addr=(0 << 5) | 1,
        rvfi_rd_wdata=(0 << 32) | 1,
    )
    mon = RVFIMonitor(dut, clk=None, nret=2, xlen=32)
    rets = mon.sample()
    assert [r.order for r in rets] == [7, 8]
    assert rets[1].rd_addr == 1 and rets[1].rd_wdata == 1 and rets[1].pc_rdata == 0x80000004
    assert rets[0].channel == 1


# --- traps, interrupts, MMIO (hand-encoded programs, no compiler needed) -------------------

def _ref_with(words, mmio=None):
    ref = SpikeRef("rv32im_zicsr", [RAM], RAM[0], mmio=mmio)
    ref.write_mem(RAM[0], b"".join(w.to_bytes(4, "little") for w in words))
    return ref


def test_mmio_load_returns_value_the_dut_read():
    lui_x6 = 0x02000337          # lui x6, 0x2000      -> x6 = 0x0200_0000
    lw_x5 = 0x00432283           # lw  x5, 4(x6)
    lb_x7 = 0x00730383           # lb  x7, 7(x6)
    ref = _ref_with([lui_x6, lw_x5, lb_x7], mmio=[(0x0200_0000, 0x1000)])
    ref.step()
    ref.push_mmio_load(0x0200_0004, 0x8899AABB)
    assert ref.step().xreg_writes == {5: 0x8899AABB}
    ref.push_mmio_load(0x0200_0004, 0x8899AABB)       # DUT reported the word; byte 3 is 0x88
    assert ref.step().xreg_writes == {7: 0xFFFFFF88}


def test_take_interrupt_enters_handler():
    nop = 0x00000013
    ref = _ref_with([nop] * 8)
    ref.set_csr(0x305, RAM[0] + 0x40)   # mtvec, direct mode
    ref.set_csr(0x304, 0x80)            # mie.MTIE
    ref.set_csr(0x300, 0x8)             # mstatus.MIE
    ref.step()
    s = ref.take_interrupt(0x80)
    assert s.trapped and s.mcause == 0x8000_0007
    assert ref.pc == RAM[0] + 0x40
    assert ref.csr(0x341) == RAM[0] + 4  # mepc: the interrupted instruction
    assert ref.csr(0x344) & 0x80 == 0    # line lowered again


def test_masked_interrupt_is_not_taken():
    ref = _ref_with([0x00000013] * 4)
    ref.set_csr(0x304, 0x80)            # MTIE set but mstatus.MIE clear
    s = ref.take_interrupt(0x80)
    assert not s.trapped and ref.pc == RAM[0] + 4


def test_compressed_insn_reported_as_16_bits():
    ref = SpikeRef("rv32imc", [RAM], RAM[0])
    ref.write_mem(RAM[0], (0x0001).to_bytes(2, "little") + (0x00000013).to_bytes(4, "little"))  # c.nop
    assert ref.step().insn == 0x0001


def test_csr_read_number():
    from rvlockstep.compare import csr_read_number
    assert csr_read_number(0xC0002573) == 0xC00     # csrr a0, cycle
    assert csr_read_number(0x30529073) is None      # csrw mtvec, t0 (rd = x0)
    assert csr_read_number(0x00000073) is None      # ecall


def test_csr_compare_catches_a_dropped_write():
    from rvlockstep.reference import RefStep
    cmp = Comparator(csrs=["mscratch"])
    ret = Retirement(order=0, insn=0x34029073, pc_rdata=0x8000_0000, pc_wdata=0x8000_0004)  # csrw mscratch
    ref = RefStep(0x8000_0000, 0x34029073, 0x8000_0004, False, 0, {}, {0x340: 5}, set(), {})
    assert any("mscratch" in d.field for d in cmp.compare(ret, ref))


def test_unknown_csr_name_rejected():
    with pytest.raises(ValueError):
        Comparator(csrs=["mcycle_typo"])


def test_x0_write_flagged_and_trap_side_effects():
    from rvlockstep.reference import RefStep
    cmp = Comparator()
    ref = RefStep(0x8000_0000, 0x00000013, 0x8000_0004, False, 0, {}, {}, set(), {})
    ret = Retirement(order=0, insn=0x00000013, pc_rdata=0x8000_0000, pc_wdata=0x8000_0004, rd_wdata=7)
    assert any("x0" in d.field for d in cmp.compare(ret, ref))
    tref = RefStep(0x8000_0000, 0x00000000, 0x8000_0000, True, 2, {}, {}, set(), {})
    tret = Retirement(order=0, insn=0, pc_rdata=0x8000_0000, pc_wdata=0, trap=True, rd_addr=3, rd_wdata=1)
    assert any("rd on trap" in d.field for d in cmp.compare(tret, tref))
