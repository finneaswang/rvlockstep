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

## Current limits

Early prototype, not on PyPI. Read these before relying on it:

- Linux x86_64 only so far (built and tested with Python 3.13). macOS and aarch64 are untested.
- cocotb `>=1.8,<2` with Verilator 5.020; cocotb 2.x is untested.
- Machine mode, RV32 only (RV32I on PicoRV32, RV32IMC on Ibex). No traps beyond "both trapped",
  no interrupts, debug mode, MMIO devices or counter CSRs (`mcycle`, `minstret`, `time`).
- CSR compare and NRET>1 are unit-tested only, not on real RTL.

## Use it in a cocotb test

```python
from rvlockstep import Lockstep, SpikeRef

ref = SpikeRef.from_elf("prog.elf", isa="rv32i", mem=[(0x8000_0000, 0x1_0000)])
# ... start clock, release reset ...
result = await Lockstep(dut, dut.clk, ref).run()   # raises LockstepMismatch on divergence
```

Options: `prefix="rvfi_"`, `nret=2` (multi-issue cores, riscv-formal packing), `csrs=["mstatus", "mepc"]`
(reads `rvfi_csr_<name>_wmask/_wdata`), `signal_map={"rd_wdata": "u_core.wb_data"}` for cores whose RVFI
signals are named differently or live deeper in the hierarchy, `history=16`, `stop_on_ebreak=True` (stops on `ebreak` and `c.ebreak`).

The DUT and Spike must start from the same memory image and PC. `rvlockstep.tools.hexfile` turns an ELF
into a `$readmemh` file for the RTL memory.

## Install

Linux x86_64, Python 3.9+. The package vendors upstream Spike (`third_party/riscv-isa-sim`) and links it
statically into the extension, so there is no separate Spike install and no `dtc` needed at run time.

From a built wheel (0.2 s, the wheel is 3.4 MB):

```sh
pip install rvlockstep-0.0.1-cp313-cp313-linux_x86_64.whl
```

From the source tree or the sdist, which compiles Spike first (about 4.5 min on 4 cores; needs a C++20
compiler and `make`; no Boost or dtc):

```sh
pip install .                      # or: pip install rvlockstep-0.0.1.tar.gz
python -m build                    # makes dist/*.tar.gz and dist/*.whl
```

`RVLOCKSTEP_JOBS=8` sets the Spike build parallelism. `SPIKE_PREFIX=/opt/spike pip install -e .` links an
already-installed Spike instead (developer mode).

cocotb is pinned to `>=1.8,<2` because the examples were run on cocotb 1.9.2 with Verilator 5.020
(cocotb 2.x needs Verilator 5.036+ and is untested).

## Quickstart: run the examples

Needs `verilator` (5.020 tested) and `riscv64-unknown-elf-gcc` on PATH, plus rvlockstep installed as above.

```sh
cd examples/picorv32
programs/build.sh                         # builds build/*.elf + build/*.hex
make PROGRAM=build/sort.elf               # lockstep run, ends with "TESTS=2 PASS=1 FAIL=0 SKIP=1"
make PROGRAM=build/rand1.elf BUG=RVLS_BUG_SLTU   # injected bug: fails with a DIVERGENCE report

cd ../ibex                                # lowRISC Ibex, RV32IMC, RTL vendored in vendor/
programs/build.sh
make PROGRAM=build/sort_imc.elf           # first build of Ibex takes ~25 s
make PROGRAM=build/randc1.elf BUG=RVLS_BUG_IBEX_CLWSP
```

`BUG` on PicoRV32 also accepts PicoRV32's own riscv-formal bug set, `PICORV32_TESTBUG_001` … `005`.
Ibex bugs: `RVLS_BUG_IBEX_SRA`, `RVLS_BUG_IBEX_CLWSP`, `RVLS_BUG_IBEX_DIVZERO` (see
`examples/ibex/vendor/PATCHES.md`). Set `RESULT_JSON=out.json` to get a one-line JSON result per run.

See `docs/NOTES.md` for measured results, limitations and packaging notes.

## Status

Prototype. Tested on two cores, both NRET=1, machine mode, no interrupts: PicoRV32 (RV32I) and lowRISC Ibex
(RV32IMC). Verilator 5.020, cocotb 1.9.2, upstream Spike `1d1fdefd` (2026-12-04), Python 3.13,
x86_64 Linux. macOS and aarch64 builds are untested.

Third-party code: `third_party/riscv-isa-sim` is Spike (BSD-3-Clause, see `third_party/VENDORED.md`);
`examples/picorv32/rtl/picorv32.v` is PicoRV32 (ISC, commit in `rtl/PICORV32_COMMIT`) with one added
`RVLS_BUG_SLTU` ifdef; `examples/ibex/vendor/` is lowRISC Ibex (Apache-2.0, commit in `IBEX_COMMIT`) with
three added `RVLS_BUG_*` ifdefs.

## License

Apache License 2.0, see `LICENSE`. Third-party code keeps its own license; see `NOTICE`.
