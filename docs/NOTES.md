# Development notes (2026-12-05, updated 2026-12-19)

## Measured results (Ubuntu 24.04 x86_64, 4 vCPU; Verilator 5.020; cocotb 1.9.2; Spike 1d1fdefd)

Programs: `basic.S` (directed, every RV32I instruction), `sort.c` (insertion sort + checksum, -O2),
`rand1..10` (seeded random RV32I streams, 2000 instructions each, `programs/gen_random.py`).

| Core build | Result |
|---|---|
| unmodified PicoRV32 | all 12 programs pass; 82 / 8734 / ~2200 instructions each matched one by one |
| `RVLS_BUG_SLTU` (unsigned compare ignores bit 31) | **basic.S passes (bug missed)**; sort caught at retirement #1503 (bltu → wrong pc_wdata); rand1–10 all caught, at #45 … #595 |
| `PICORV32_TESTBUG_001` (regfile writes rd^1) | caught at #1 on every program tried (basic, sort, rand1–3) |
| `PICORV32_TESTBUG_002` (regfile writes data^1) | caught at #1 on every program tried |
| `PICORV32_TESTBUG_003` (RVFI rd_addr^1) | caught at #0 |
| `PICORV32_TESTBUG_004` (RVFI rd_wdata^1) | caught at #0 |
| `PICORV32_TESTBUG_005` (RVFI pc_wdata^4) | caught at #0 |

Speed, `sort.elf` (8734 instructions, 47,789 cycles), 3 runs each:
- cocotb clock + RVFI valid polling only (no Spike, no compare): 2.62–2.67 s
- full lockstep: 3.22–3.48 s → lockstep adds ~26 %, about 80 µs per retired instruction
- Spike stepping alone: 1.7 µs/step raw binding, 5.1 µs/step through `SpikeRef` (Python dict building)
- So the bottleneck is cocotb's per-cycle Python callback (~55 µs/cycle) and VPI reads, not Spike.

Unit tests (`pytest tests`, no simulator): 5 pass — Spike reference, comparator accept/reject, CSR compare,
NRET=2 unpacking with fake signals. CSR compare and NRET>1 are only unit-tested, not tested on real RTL.

## Prior art checked (2026-12-05)
- PySpike / PyPI `spike` 0.0.5.dev20 (huimtlab, Apache-2.0): broad pybind11 binding of Spike; *does* expose
  `processor_t.step`, `state.pc`, `XPR`, commit-log maps (installed and inspected on Python 3.12). Wheels:
  cp38–cp312 manylinux x86_64 only. No RVFI / cocotb / compare layer. Candidate backend instead of our own binding.
- rivosinc/hammer: C++/Python step API over Spike, meson build, not on PyPI; its `sim_t` constructor call no
  longer matches current upstream Spike's signature.
- merledu/coco-rvtb (13★, last merge 2025-12-13): cocotb + pyuvm testbench comparing RVFI against hammer; proof
  of concept on Ibex only; a repo with submodules, not an installable library.
- Ibex cosim (lowRISC Spike fork + VCS/DPI), SpinalHDL rvls (modified Spike), TestRIG (RVFI-DII + Haskell),
  OpenHW CORE-V-VERIF (ImperasDV / Spike tandem in SystemVerilog), and many single-core student repos
  ("Spike lockstep" bound to their own core).

## Limitations of the prototype (updated 2026-12-19)
- Traps: Spike and the DUT must agree on the trap vector; mcause/mepc/mtval are checked only when
  the program reads them (the shared `traps.S` does). RVFI carries no trap cause.
- Interrupts: followed only when the caller says which mip bits to raise. With `irq_lines` (round 4)
  an interrupt entry with no line up, or a line left pending while enabled for more than
  `irq_latency` retirements, is a mismatch; the exact entry boundary (latency) is still taken from
  the DUT. Without `irq_lines`, the DUT's claim that an interrupt happened is trusted.
- Device reads are replayed from the DUT, so a wrong value from a device itself isn't caught.
- Debug mode, WFI timing, S-mode/virtual memory, RV64, F/D, V: not handled or untested.
- Loads: data checked through rd only; the read-address check is a subset check because some cores
  report whole-word read masks.
- Timing-only bugs (e.g. a predictor that mispredicts more) are invisible to any retirement
  checker.
- Spike starts with all registers zero and PC set directly (bootrom skipped).

## Packaging (2026-12-18)
- Spike is vendored at `third_party/riscv-isa-sim` (upstream `1d1fdefd`, softfloat submodule included) and
  built by `setup.py` (configure `--without-boost*`, then `make libriscv.a libdisasm.a libsoftfloat.a
  libfesvr.a libfdt.a`), linked with `--whole-archive` so Spike's static registrations survive, `-s` to strip.
- The binding builds `sim_t` with `dtb_enabled=false`, so Spike never runs the external `dtc` binary.
  Checked by running with `dtc` removed from PATH.
- Measured in fresh `uv` venvs (Python 3.13, 4 vCPU):
  - sdist 754 KB; `pip install rvlockstep-0.0.1.tar.gz` 4 m 44 s wall (14 m 35 s CPU)
  - wheel 3.36 MB (`linux_x86_64` tag, not manylinux); install 0.2 s; extension 13.9 MB, `ldd` shows only
    libstdc++/libgcc/libc/libm (no libriscv.so). Unstripped it was 311 MB.
  - in that venv: 5/5 unit tests pass; Spike steps `sort.elf` at 2.7–2.8 µs/step through the binding loop.
- cocotb: an unpinned `cocotb>=1.8` pulled cocotb 2.1.0, whose Verilator makefile refuses Verilator < 5.036.
  Pinned `cocotb>=1.8,<2` then. (Superseded in round 3: the pin is now `>=1.8,<3`; cocotb 2.1 was run
  with Verilator 5.054, see below. CI pins `cocotb<2` because Ubuntu's apt Verilator is 5.020.)
- Not done: manylinux/cibuildwheel, macOS arm64 (`--whole-archive` is GNU ld; macOS needs `-force_load`),
  aarch64, Python versions other than 3.13.

## Second core: lowRISC Ibex (2026-12-18)
- RTL: lowRISC/ibex `b7dbf47a` (2026-12-18), vendored in `examples/ibex/vendor` as the file set fusesoc 2.4.3
  produces for `lowrisc:ibex:ibex_simple_system`, minus the simple_system top, tracer and DPI C++.
  Config: RV32IMC (RV32MFast, Zca+Zcb, no B), no icache/PMP, `-DRVFI`.
- Harness `examples/ibex/rtl/tb_ibex.sv`: 64 KiB RAM at 0x80000000, grant at once, data next cycle; boot_addr
  0x80000000, so programs start at 0x80000080 (`programs/link.ld`). No CSR signals checked (Ibex has no
  `rvfi_csr_*`).
- Programs: basic, sort (rv32i), sort_imc and muldiv (rv32imc; muldiv covers div/rem by zero, INT_MIN/-1,
  mulh*), rand1–10 (rv32i), randc1–10 (`gen_random.py --imc`: sp as data base so loads/stores compress to
  c.lwsp/c.swsp, plus M ops; about 136 compressed instructions each).

| Ibex build | Result |
|---|---|
| unmodified | all 24 programs pass (82 … 8734 instructions each, compared one by one) |
| `RVLS_BUG_IBEX_SRA` (sra fills with bit 30) | directed programs miss it; rand1–3 caught at #118/#337/#89, randc1–3 at #299/#330/#343 |
| `RVLS_BUG_IBEX_CLWSP` (c.lwsp drops offset bit 5) | only randc catches it: #422/#114/#121 (mem read address); all rv32i programs and sort_imc miss it |
| `RVLS_BUG_IBEX_DIVZERO` (div by 0 → 0x7fffffff) | muldiv #32, randc1–3 #159/#96/#160; others miss it |

Speed, Ibex `sort.elf` (8734 instructions, 13,697 cycles), 3 runs: cocotb-only loop 0.88–0.90 s, lockstep
1.35–1.39 s (+53 %, ~54 µs extra per instruction). Overhead share is higher than on PicoRV32 because Ibex
needs far fewer cycles per instruction, so per-retirement Python work dominates. First Verilator build of
Ibex: 25 s.

Library bugs found by the second core (fixed):
- Spike's raw fetch returned 32 bits for compressed instructions (`0xbfdd0291` vs RVFI `0x0291`);
  `SpikeRef.step` now masks to 16 bits when `insn[1:0] != 11`.
- `stop_on_ebreak` only knew the 32-bit `ebreak`; gcc emits `c.ebreak` (0x9002) for rv32*c, so the DUT
  trapped to mtvec and diverged. Both encodings now stop the run.
- Ibex sets `rvfi_mem_rmask` on every non-store instruction. The compare was already tolerant (reference
  read bytes must be a subset), but the report printed "ld @…" for ALU ops; it now prints a load only when
  Spike also read memory.

## Round 3 (2026-12-19): traps, interrupts, MMIO, a third core, mutation suite, cocotb 2

Environment as above, plus Verilator 5.054 built from source and cocotb 2.1.0 in a second venv.

### Library
- Spike binding: MMIO replay regions (a device that returns the value the DUT read, pushed from
  RVFI before the step), backdoor mip writes, `set_csr`. CSR and mcause values masked to XLEN.
- `Lockstep`: `stop_pc` / `stop_on_halt`; asynchronous interrupts followed when the DUT retires a
  handler instruction with `rvfi_intr` that Spike didn't trap into (raise the given mip bits, let
  Spike take the trap, lower them); reads of `cycle`/`time`/`mip` (and their `m`/`h` forms) copied
  from the DUT; `on_trap` hook for implementation-defined trap behaviour.
- A mismatch in `pc_wdata` alone is held for one retirement: if the next retirement is an
  interrupt entry at that address, it is accepted (riscv-formal's `pc_fwd` check skips this case
  too; rv32i-cpu reports the handler address there). xRET `pc_wdata` isn't checked (Ibex reports
  pc+4); the return target is checked by the next `pc_rdata`.

### Results (all clean programs pass; numbers are retirements compared one by one)
| Core | Configurations | Programs |
|---|---|---|
| PicoRV32 | as before | 12 as before, plus `trap_halt` (illegal insn → trap → halt, 4) and `misaligned` (4) |
| Ibex | as before | 24 as before, plus `traps` (ecall, ebreak, 3 illegal, misaligned load/store completing, CSR read/write/set/clear, a squashed-store guard: 93) and `irq_timer` (4 timer interrupts at test-chosen cycles: 998) |
| rv32i-cpu `dd512be` | width 1/2 × EXT_C 0/1 | 13 / 13 / 17 / 17 programs, all pass; width 2 retires up to two per cycle (sort: 8730 instructions in 8608 cycles); `traps` (130), `irq_clint` (4 CLINT timer interrupts through MMIO replay: 1222 at width 1, 1418 at width 2), `memstress` (45,353, also with a 1 KiB cache), `randm1–2` |

Implementation-defined differences that needed describing (not bugs):
- Ibex resets `mstatus` to MPIE=1, MPP=U (Spike: MPP=M with priv "m"); needs `priv="mu"` and
  `set_csr(0x300, 0x80)`.
- Ibex writes `mtval = 0` on `ebreak` (Spike writes the pc); handled by an `on_trap` hook.
- Ibex `mtvec` is 256-byte aligned and vectored only; the shared trap programs put the handler at
  a 256-byte boundary and use a vector table.
- rv32i-cpu: only `mie.MTIE` is writable in this configuration (writing 0x888 reads back 0x80;
  WARL). The shared program writes MTIE only.
- rv32i-cpu's mtvec is direct mode only.

### Mutation suite (`examples/mutation_suite.py`)
- PicoRV32 + Ibex: 11/11 mutants killed (Verilator 5.020, cocotb 1.9.2). New Ibex mutants:
  `RVLS_BUG_IBEX_ECALL` (mcause 8 instead of 11; killed by `traps` at #20) and
  `RVLS_BUG_IBEX_IRQCAUSE` (timer interrupt reported as software; killed by `irq_timer` at #147).
- rv32i-cpu with that repo's own `scripts/inject_bug.py` set (16 bugs): 15/16 killed. The
  survivor, bug 9, makes the BTB store a wrong target; mispredictions are corrected, so no retired
  instruction is wrong. A retirement-level checker can't see it; the suite marks it as expected.
- The first rv32i-cpu run killed 12/16. Three bugs survived for lack of stimulus, and new programs
  caught them: bug 12 (`mulhsu` signedness) needed `randm` (random M-extension ops); bug 14
  (a younger store committing after a trap) needed the squashed-store guard in `traps`; bug 17
  (dirty-line eviction in the 1 KiB cache) needed `memstress`.

### Speed (Ibex `sort.elf`, 8734 retirements, 3 runs each)
- cocotb 1.9.2 + Verilator 5.020: lockstep 1.32–1.40 s, cocotb-only loop 0.83–0.89 s (same as
  round 2; the new features cost nothing measurable here).
- cocotb 2.1.0 + Verilator 5.054: lockstep 0.58–0.61 s, cocotb-only loop 0.21–0.22 s. The cocotb
  loop is about 4× faster, so rvlockstep's own per-retirement Python work (about 43 µs) is now
  most of the time; that is the next thing to optimise.

### Packaging, CI
- macOS: `setup.py` links with `-force_load` on Darwin. Not built or run anywhere yet.
- GitHub Actions workflow (`.github/workflows/ci.yml`): wheel + unit tests on Linux, mutation
  suite on Linux, macOS job on demand. Its first run did not start: GitHub reported that the
  account's recent payments failed or its spending limit is too low (private repo). Not verified.
- cocotb dependency relaxed to `>=1.8,<3`.
- Round 4: CI installs Verilator and the RISC-V gcc before the unit tests (so the
  comparator tests that need an ELF don't skip) and pins `cocotb<2` (apt Verilator is 5.020).

## Hooking a new core
1. Make the core's RVFI ports reachable from the cocotb toplevel (top ports, or `signal_map` with dotted paths).
2. Dual issue: pass `nret=2`; signals must be packed per riscv-formal (channel i in bits [i*w +: w]) and
   `rvfi_order` must be unique and contiguous across channels.
3. Same memory image + reset PC in RTL and Spike; end the program with `ebreak`.
4. If the core already passes riscv-formal checks, its RVFI is very likely usable as is.
