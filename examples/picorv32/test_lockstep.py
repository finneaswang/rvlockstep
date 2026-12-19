"""Run a program on the picorv32 example and check every retired instruction against Spike.
Options: see examples/common/rvls_example.py."""
import os

import cocotb

from rvls_example import run_baseline, run_lockstep

RAM = (0x8000_0000, 0x1_0000)


@cocotb.test(skip=os.environ.get("BASELINE") == "1")
async def lockstep(dut):
    await run_lockstep(dut, ram=RAM, isa="rv32i", reset="resetn", reset_active=0, irq_line=None)


@cocotb.test(skip=os.environ.get("BASELINE") != "1")
async def baseline_no_lockstep(dut):
    await run_baseline(dut, reset="resetn", reset_active=0)
