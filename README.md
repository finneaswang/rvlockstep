# rvlockstep (prototype)

Retirement-level lockstep co-simulation of RISC-V cores against [Spike](https://github.com/riscv-software-src/riscv-isa-sim), for [cocotb](https://www.cocotb.org/).

Your core exposes retired instructions over **RVFI** (the riscv-formal interface). rvlockstep reads every retirement, steps Spike by exactly one instruction, and compares PC, instruction, destination register, next PC, memory writes, load addresses and (optionally) CSR writes. On the first divergence it stops the test with a report like this one (real output, PicoRV32 with an injected SLTU bug):

```
rvlockstep: DIVERGENCE at retirement #238 (rvfi_order=238), sim time 11920 ns
  instruction: pc=0x800003fc insn=0x8f9db293  sltiu   t0, s11, -1799
  mismatches:
    rd_wdata x5(t0)  DUT=0x00000000  Spike=0x00000001
  last 16 retirements before it (all matched Spike):
    #234    0x800003ec  sra     s4, tp, t6           x20=0xd5000000
    #235    0x800003f0  sub     sp, ra, s11          x2=0x5c7a43c7
    #236    0x800003f4  sra     a2, t5, a4           x12=0xffffff71
    #237    0x800003f8  sh      t6, 100(a0)          st 2B @0x8000263c = 01 00
  Spike non-zero GPRs now: ra=0xdc7a4350 sp=0x5c7a43c7 ...
```

## Use it in a cocotb test

```python
from rvlockstep import Lockstep, SpikeRef

ref = SpikeRef.from_elf("prog.elf", isa="rv32i", mem=[(0x8000_0000, 0x1_0000)])
# ... start clock, release reset ...
result = await Lockstep(dut, dut.clk, ref).run()   # raises LockstepMismatch on divergence
```

Options: `prefix="rvfi_"`, `nret=2` (multi-issue cores, riscv-formal packing), `csrs=["mstatus", "mepc"]`
(reads `rvfi_csr_<name>_wmask/_wdata`), `signal_map={"rd_wdata": "u_core.wb_data"}` for cores whose RVFI
signals are named differently or live deeper in the hierarchy, `history=16`, `stop_on_ebreak=True`.

The DUT and Spike must start from the same memory image and PC. `rvlockstep.tools.hexfile` turns an ELF
into a `$readmemh` file for the RTL memory.

## Build (prototype state)

Needs an installed upstream Spike (headers + `libriscv.so`):

```sh
git clone https://github.com/riscv-software-src/riscv-isa-sim && cd riscv-isa-sim
git submodule update --init
mkdir build && cd build && ../configure --prefix=/opt/spike && make -j && make install
SPIKE_PREFIX=/opt/spike pip install -e .
```

## Example: PicoRV32 + Verilator

```sh
cd examples/picorv32
programs/build.sh build                  # needs riscv64-unknown-elf-gcc
make PROGRAM=build/sort.elf              # lockstep run
make PROGRAM=build/sort.elf BUG=RVLS_BUG_SLTU   # with an injected RTL bug
```

`BUG` also accepts PicoRV32's own riscv-formal bug set, `PICORV32_TESTBUG_001` … `005`.

See `docs/NOTES.md` for measured results, limitations and packaging notes.

## Status

Prototype. Tested only on RV32I, machine mode, PicoRV32 (NRET=1), Verilator 5.020, cocotb 1.9.2,
upstream Spike `1d1fdefd` (2026-12-04), Python 3.13, x86_64 Linux. License not chosen yet.

`examples/picorv32/rtl/picorv32.v` is PicoRV32 (ISC license, commit in `rtl/PICORV32_COMMIT`) with one added `RVLS_BUG_SLTU` ifdef for the bug-injection demo.
