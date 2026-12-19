"""Shared cocotb test body for the examples. Each example's test_lockstep.py only says how to
reset its core and where its RAM is. Options come from environment variables set by the
Makefile or on the command line:

  PROGRAM         ELF to run (required)
  RESULT_JSON     write a one-line JSON result here
  RVLS_ISA        Spike ISA string (default from the example)
  RVLS_PRIV       Spike privilege modes, "m" or "mu" (default from the example)
  RVLS_NRET       RVFI channels (default 1)
  RVLS_STOP       stop when the DUT retires the instruction at this ELF symbol (e.g. _pass)
  RVLS_MMIO       base:size[,base:size] regions replayed from the DUT (e.g. 0x2000000:0x10000)
  RVLS_INIT_CSRS  csr=value[,csr=value] written into Spike before the run, for the core's
                  implementation-defined reset values (e.g. 0x300=0x80 for Ibex's mstatus)
  RVLS_IRQ_BITS   mip bit of the core's interrupt line (e.g. 0x80, machine timer). The line itself
                  is read from the DUT (irq_signal / irq_line of the example), so spurious and lost
                  interrupts are caught
  RVLS_IRQ_AT     cycles at which the test raises the DUT's irq line (comma separated); the line
                  drops when the DUT enters its handler
  BASELINE=1      run the cocotb loop without Spike, to measure overhead
"""
import json
import os
import time

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ReadOnly, RisingEdge

from rvlockstep import Lockstep, LockstepMismatch, SpikeRef

EBREAKS = (0x00100073, 0x9002)


def _clock(dut):
    try:  # cocotb 2.x renamed units= to unit=
        return Clock(dut.clk, 10, unit="ns")
    except TypeError:
        return Clock(dut.clk, 10, units="ns")


async def _reset(dut, name, active):
    # Start deasserted and then assert, so cores with asynchronous resets see a real edge
    # (Ibex gates its clock during reset; without the edge its flops keep their power-on value).
    sig = getattr(dut, name)
    sig.value = 1 - active
    await RisingEdge(dut.clk)
    sig.value = active
    for _ in range(5):
        await RisingEdge(dut.clk)
    sig.value = 1 - active


async def _drive_irq(dut, line, at_cycles):
    sig = getattr(dut, line)
    sig.value = 0
    cycle = 0
    for target in sorted(at_cycles):
        while cycle < target:
            await RisingEdge(dut.clk)
            cycle += 1
        sig.value = 1
        while True:  # hold until the core enters a handler
            await RisingEdge(dut.clk)
            cycle += 1
            await ReadOnly()
            if int(dut.rvfi_valid.value) and int(dut.rvfi_intr.value):
                break
        await RisingEdge(dut.clk)
        cycle += 1
        sig.value = 0


def _regions(text):
    out = []
    for part in filter(None, (text or "").split(",")):
        base, size = part.split(":")
        out.append((int(base, 0), int(size, 0)))
    return out


def _signal(dut, path):
    obj = dut
    for part in path.split("."):
        obj = getattr(obj, part)
    return obj


async def run_lockstep(dut, *, ram, isa, reset="reset", reset_active=1, irq_line=None,
                       irq_signal=None, init_csrs=None, priv="m", on_trap=None, xret_pc_wdata=True):
    """``irq_line``: top-level input the test drives (RVLS_IRQ_AT); ``irq_signal``: dotted path of
    the core's internal interrupt-pending line. Either is read as the DUT's interrupt line."""
    elf = os.environ["PROGRAM"]
    # Anything but a clean return from run() is a failure, setup errors included: "error" unless
    # it was a divergence.
    status, detail, retired = "error", "run did not complete", None
    t0 = time.perf_counter()
    try:
        nret = int(os.environ.get("RVLS_NRET", "1"))
        stop = os.environ.get("RVLS_STOP") or None
        ref = SpikeRef.from_elf(elf, isa=os.environ.get("RVLS_ISA", isa), mem=[ram],
                                priv=os.environ.get("RVLS_PRIV", priv),
                                mmio=_regions(os.environ.get("RVLS_MMIO")))
        for item in filter(None, os.environ.get("RVLS_INIT_CSRS", init_csrs or "").split(",")):
            num, val = item.split("=")
            ref.set_csr(int(num, 0), int(val, 0))
        irq_bits = int(os.environ.get("RVLS_IRQ_BITS", "0"), 0)
        irq_lines = None
        if irq_bits and (irq_signal or irq_line):
            sig = _signal(dut, irq_signal or irq_line)
            irq_lines = lambda: irq_bits if int(sig.value) else 0  # noqa: E731
        cocotb.start_soon(_clock(dut).start())
        if irq_line:
            at = [int(c) for c in filter(None, os.environ.get("RVLS_IRQ_AT", "").split(","))]
            if at:
                cocotb.start_soon(_drive_irq(dut, irq_line, at))
            else:
                getattr(dut, irq_line).value = 0
        await _reset(dut, reset, reset_active)
        t0 = time.perf_counter()
        ls = Lockstep(dut, dut.clk, ref, nret=nret, stop_pc=stop, stop_on_ebreak=stop is None,
                      interrupts=None if irq_lines else (irq_bits or None), irq_lines=irq_lines,
                      on_trap=on_trap, xret_pc_wdata=xret_pc_wdata)
        res = await ls.run()
        retired = res.retired
        detail = f"{res.retired} instructions matched, {res.cycles} cycles, stop={res.reason}"
        if ls.interrupts_taken:
            detail += f", interrupts={ls.interrupts_taken}"
        if not retired:
            raise AssertionError("lockstep returned after 0 retirements")
        status = "pass"
    except LockstepMismatch as e:
        status, detail = "mismatch", str(e)
        raise
    except BaseException as e:
        status, detail = "error", f"{type(e).__name__}: {e}"
        raise
    finally:
        wall = time.perf_counter() - t0
        out = os.environ.get("RESULT_JSON")
        if out:
            with open(out, "w") as f:
                json.dump({"program": os.path.basename(elf), "status": status, "retired": retired,
                           "wall_s": round(wall, 3), "detail": detail}, f)
        dut._log.info("lockstep %s in %.2fs wall: %s", status, wall,
                      detail if status == "pass" else "see report")


async def run_baseline(dut, *, reset="reset", reset_active=1):
    """Same clocking and RVFI sampling, no Spike and no compare: measures cocotb overhead."""
    cocotb.start_soon(_clock(dut).start())
    await _reset(dut, reset, reset_active)
    nret = int(os.environ.get("RVLS_NRET", "1"))
    t0 = time.perf_counter()
    n = 0
    while True:
        await RisingEdge(dut.clk)
        await ReadOnly()
        valid = int(dut.rvfi_valid.value)
        if valid:
            insn = int(dut.rvfi_insn.value)
            for ch in range(nret):
                if (valid >> ch) & 1:
                    n += 1
                    if (insn >> (32 * ch)) & 0xFFFFFFFF in EBREAKS:
                        dut._log.info("baseline: %d retirements in %.3fs wall", n,
                                      time.perf_counter() - t0)
                        return
