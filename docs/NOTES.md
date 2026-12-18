# Development notes (2026-12-05, updated 2026-12-18)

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

## Limitations of the prototype
- Traps: compared only as "both trapped / both didn't". mcause is not visible over RVFI, and after a trap the
  DUT and Spike must agree on mtvec. PicoRV32 halts on trap, so trap handling is untested.
- Interrupts, debug mode, WFI, MMIO devices, timers: not handled (Spike would need to be told when the DUT takes
  an interrupt, or reads from a device must be injected into Spike — the classic lockstep problems).
- Loads: data checked through rd only; read address check is a subset check because PicoRV32 reports whole-word
  read masks.
- `mcycle`/`minstret`/`time` reads will mismatch by design; needs a "copy DUT value into Spike" hook.
- RV64, F/D, V: untested. C and M are tested on Ibex only.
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
  Pinned `cocotb>=1.8,<2` for now; cocotb 2.x support is untested.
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

## Hooking a new core (e.g. the rv32i-cpu repo, not attached to this workspace)
1. Make the core's RVFI ports reachable from the cocotb toplevel (top ports, or `signal_map` with dotted paths).
2. Dual issue: pass `nret=2`; signals must be packed per riscv-formal (channel i in bits [i*w +: w]) and
   `rvfi_order` must be unique and contiguous across channels.
3. Same memory image + reset PC in RTL and Spike; end the program with `ebreak`.
4. If the core already passes riscv-formal checks, its RVFI is very likely usable as is.
