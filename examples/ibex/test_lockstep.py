"""Run a program on Ibex and check every retired instruction against Spike."""
import json
import os
import time

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import RisingEdge

from rvlockstep import Lockstep, LockstepMismatch, SpikeRef

RAM = (0x8000_0000, 0x1_0000)


@cocotb.test(skip=os.environ.get("BASELINE") == "1")
async def lockstep(dut):
    elf = os.environ["PROGRAM"]
    ref = SpikeRef.from_elf(elf, isa="rv32imc", mem=[RAM])
    cocotb.start_soon(Clock(dut.clk, 10, units="ns").start())
    dut.rst_n.value = 0
    for _ in range(5):
        await RisingEdge(dut.clk)
    dut.rst_n.value = 1
    t0 = time.perf_counter()
    status, detail, retired = "pass", "", None
    try:
        res = await Lockstep(dut, dut.clk, ref).run()
        retired = res.retired
        detail = f"{res.retired} instructions matched, {res.cycles} cycles"
    except LockstepMismatch as e:
        status, detail = "mismatch", str(e)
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


@cocotb.test(skip=os.environ.get("BASELINE") != "1")
async def baseline_no_lockstep(dut):
    """Same clocking and RVFI sampling, no Spike and no compare: measures cocotb overhead."""
    from cocotb.triggers import ReadOnly
    cocotb.start_soon(Clock(dut.clk, 10, units="ns").start())
    dut.rst_n.value = 0
    for _ in range(5):
        await RisingEdge(dut.clk)
    dut.rst_n.value = 1
    t0 = time.perf_counter()
    n = 0
    while True:
        await RisingEdge(dut.clk)
        await ReadOnly()
        if int(dut.rvfi_valid.value):
            n += 1
            if int(dut.rvfi_insn.value) in (0x00100073, 0x9002):
                break
    dut._log.info("baseline: %d retirements in %.3fs wall", n, time.perf_counter() - t0)
