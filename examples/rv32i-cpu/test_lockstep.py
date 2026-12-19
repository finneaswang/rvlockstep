"""Run a program on the rv32i-cpu example and check every retired instruction against Spike.
Options: see examples/common/rvls_example.py."""
import os

import cocotb

from rvls_example import run_baseline, run_lockstep

RAM = (0x0, 0x1_0000)


@cocotb.test(skip=os.environ.get("BASELINE") == "1")
async def lockstep(dut):
    await run_lockstep(dut, ram=RAM, isa="rv32im_zicsr", reset="reset", reset_active=1, irq_line=None,
                       irq_signal="u_core.g_machine.u_machine.mtip")  # CLINT timer line


@cocotb.test(skip=os.environ.get("BASELINE") != "1")
async def baseline_no_lockstep(dut):
    await run_baseline(dut, reset="reset", reset_active=1)
