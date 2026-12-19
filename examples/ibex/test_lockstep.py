"""Run a program on the ibex example and check every retired instruction against Spike.
Options: see examples/common/rvls_example.py."""
import os

import cocotb

from rvls_example import run_baseline, run_lockstep

RAM = (0x8000_0000, 0x1_0000)


def ibex_trap(ret, ref, step):
    """Ibex writes mtval = 0 on ebreak (allowed by the spec); Spike writes the pc."""
    if step.mcause == 3:
        ref.set_csr(0x343, 0)


@cocotb.test(skip=os.environ.get("BASELINE") == "1")
async def lockstep(dut):
    await run_lockstep(dut, ram=RAM, isa="rv32imc_zicsr_zicclsm", reset="rst_n", reset_active=0, irq_line="irq_timer",
                       init_csrs="0x300=0x80", priv="mu",
                       on_trap=ibex_trap,
                       xret_pc_wdata=False)  # Ibex reports pc+4 as mret's rvfi_pc_wdata  # Ibex has U-mode; resets mstatus to MPIE=1, MPP=U


@cocotb.test(skip=os.environ.get("BASELINE") != "1")
async def baseline_no_lockstep(dut):
    await run_baseline(dut, reset="rst_n", reset_active=0)
