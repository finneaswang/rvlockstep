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

- Built and tested on Linux x86_64 with Python 3.13 only. macOS arm64 and aarch64 Linux have not been
  built yet. The CI workflow exists but has not run yet (the repository's Actions minutes were not
  available), so nothing here is CI-verified.
- RV32 only, machine mode plus U-mode CSR state; no S-mode, virtual memory, debug mode, F/D/V.
- Asynchronous interrupts are followed only when you tell `Lockstep` which mip bits to raise. With
  `irq_lines` (the core's interrupt input as seen by the testbench) it also catches spurious and lost
  interrupts; without it, an interrupt the DUT claims is trusted, and the cause is still checked by
  stepping Spike into the handler. Interrupt latency itself is not checked.
- Reads of devices (timers, UARTs) must be declared as MMIO regions so Spike replays the DUT's
  values. Those values are trusted: a device that returns the wrong value is outside the check.
- Cores differ from Spike where the spec allows it (reset values, `mtval` on `ebreak`, WARL CSR
  bits). Those differences show up as divergences until you describe them with `init_csrs`-style
  writes or an `on_trap` hook; the examples show how.
- CSR compare through `rvfi_csr_*` is unit-tested only, and is skipped on trapping retirements; the
  examples check CSRs by reading them.
- A checker that compares retirements cannot see timing-only bugs (e.g. a wrong branch prediction
  that is later corrected), and it is only as good as the programs you run.

## Use it in a cocotb test

```python
from rvlockstep import Lockstep, SpikeRef

ref = SpikeRef.from_elf("prog.elf", isa="rv32im_zicsr", mem=[(0x8000_0000, 0x1_0000)])
# ... start clock, release reset ...
result = await Lockstep(dut, dut.clk, ref).run()   # raises LockstepMismatch on divergence
```

`Lockstep` options:

- `prefix="rvfi_"`, `signal_map={"rd_wdata": "u_core.wb_data"}`: where the RVFI signals are.
- `nret=2`: multi-issue cores (riscv-formal packing, channel *i* in bits `[i*w +: w]`).
- `stop_on_ebreak=True` (`ebreak` and `c.ebreak`), `stop_pc="_pass"` (an address or ELF symbol),
  `stop_on_halt=True` (`rvfi_halt`).
- `interrupts=1 << 7`: the mip bits Spike raises when the DUT enters a handler with `rvfi_intr`
  that Spike didn't trap into (or a callable that returns them).
- `irq_lines=lambda: int(dut.irq_timer.value) << 7`: the interrupt lines the DUT sees, as mip bits.
  An `rvfi_intr` with no line up fails as a spurious interrupt, and a line left pending while enabled
  for more than `irq_latency=64` retirements fails as a lost interrupt.
- `xret_pc_wdata=False`: for cores (like Ibex) whose `mret` reports `pc+4` as `rvfi_pc_wdata`
  instead of the return address. Off by default, so a wrong `mret` target is caught.
- `volatile_csrs`: CSR reads copied from the DUT instead of compared (`cycle`, `time`, `mip`, ... by
  default).
- `on_trap(ret, ref, step)`: apply the core's implementation-defined trap behaviour to Spike.
- `csrs=["mstatus", "mepc"]`: compare `rvfi_csr_<name>_wmask/_wdata` writes.

`SpikeRef` options: `priv="mu"` for cores with U-mode, `mmio=[(0x0200_0000, 0x10000)]` for device
regions (loads there return what the DUT read), `ref.set_csr(num, value)` for reset values. A DUT
value that Spike never loads, or a Spike load from a device region with no DUT value, is a mismatch.

The DUT and Spike must start from the same memory image and PC. `python -m rvlockstep.tools.hexfile`
turns an ELF into a `$readmemh` file (`--bytes` for byte-wide memories).

## Install

Linux x86_64, tested with Python 3.13 (macOS arm64 has build flags but has not been compiled yet;
other Python versions are untested). The package vendors upstream Spike (`third_party/riscv-isa-sim`) and links it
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

cocotb 1.9 and 2.x both work. Tested: cocotb 1.9.2 with Verilator 5.020 and 5.054, cocotb 2.1.0
with Verilator 5.054 (cocotb 2.x itself requires Verilator 5.036 or newer).

## Quickstart: run the examples

Needs `verilator` and `riscv64-unknown-elf-gcc` on PATH, plus rvlockstep installed as above.

```sh
cd examples/picorv32
programs/build.sh                         # builds build/*.elf + build/*.hex
make PROGRAM=build/sort.elf               # lockstep run, ends with "TESTS=2 PASS=1 FAIL=0 SKIP=1"
make PROGRAM=build/rand1.elf BUG=RVLS_BUG_SLTU   # injected bug: fails with a DIVERGENCE report

cd ../ibex                                # lowRISC Ibex, RV32IMC, RTL vendored in vendor/
programs/build.sh
make PROGRAM=build/sort_imc.elf           # first build of Ibex takes ~25 s
make PROGRAM=build/traps.elf RVLS_STOP=_pass                       # ecall, ebreak, illegal, CSRs
make PROGRAM=build/irq_timer.elf RVLS_STOP=_pass RVLS_IRQ_BITS=0x80 RVLS_IRQ_AT=200,537,901,1290
```

| Example | Core | What it covers |
|---|---|---|
| `examples/picorv32` | PicoRV32, RV32I, vendored | ALU/branch/memory, traps that halt |
| `examples/ibex` | lowRISC Ibex, RV32IMC, vendored | compressed, M, traps, CSRs, timer interrupts from an irq line |
| `examples/rv32i-cpu` | the author's 5-stage pipeline (not vendored; its repository is private for now, so this example only runs with access to it; set `RV32I_CPU_ROOT`) | single and dual issue (NRET=2), compressed, traps, CLINT timer interrupts through MMIO replay |

All example options are environment variables, listed at the top of `examples/common/rvls_example.py`.
`RESULT_JSON=out.json` writes a one-line JSON result per run.

### Mutation suite

`python examples/mutation_suite.py picorv32 ibex` runs every program on the clean cores, then each
named mutant (bugs behind `ifdef`s, listed in `examples/ibex/vendor/PATCHES.md` and the PicoRV32
riscv-formal bug set) until one program diverges. It exits non-zero if a clean run fails or any
mutant survives; the CI workflow is set up to run it, but has not run yet. A mutant counts as caught
only when a program diverges from Spike; a hang or a crash does not count. With `RV32I_CPU_ROOT` set,
`rv32i-cpu` runs that core's own injected-bug set.

## Status

Prototype. See `docs/NOTES.md` for measured results and `REVIEW_NOTES.md` for what is measured and
what is not.

Third-party code: `third_party/riscv-isa-sim` is Spike (BSD-3-Clause, see `third_party/VENDORED.md`);
`examples/picorv32/rtl/picorv32.v` is PicoRV32 (ISC, commit in `rtl/PICORV32_COMMIT`) with one added
`RVLS_BUG_SLTU` ifdef; `examples/ibex/vendor/` is lowRISC Ibex (Apache-2.0, commit in `IBEX_COMMIT`) with
five added `RVLS_BUG_*` ifdefs.

## How this was built

rvlockstep was written with AI coding agents, under the author's design and review: the author
chose the problem and the scope, decided what counts as done, and reviewed the results; the agents
wrote most of the code and ran the measurements reported in `docs/NOTES.md`. The numbers there come
from runs on the author's machine with the commands given; `REVIEW_NOTES.md` lists what an
independent review found and what is still unverified. Contributions, AI-assisted or
not, are welcome with test evidence; see `CONTRIBUTING.md`.

## License

Apache License 2.0, see `LICENSE`. Third-party code keeps its own license; see `NOTICE`.
