# Development notes (2026-12-05)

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
- RV64, C extension, F/D, V: untested. `insn` compare accepts a 16-bit match for compressed instructions.
- Spike starts with all registers zero and PC set directly (bootrom skipped).

## Packaging notes (not done)
- Today the extension links `/opt/spike/lib/libriscv.so` by rpath; the wheel (136 KB) is not self-contained.
- Options: (a) depend on PySpike's wheel and use its binding (no C++ in our package; but PySpike has no
  cp313 / macOS / aarch64 wheels and is pre-release); (b) vendor Spike as a git submodule, build `libriscv`
  statically inside our wheel with scikit-build-core + cibuildwheel (manylinux x86_64/aarch64, macOS arm64).
  Spike's configure/make build is ~4 min on 4 cores, fine for CI. macOS arm64 not tried here.
- Spike's C++ API (`sim_t`, `cfg_t`) changes between commits; pin a Spike commit per release.

## Hooking a new core (e.g. the rv32i-cpu repo, not attached to this workspace)
1. Make the core's RVFI ports reachable from the cocotb toplevel (top ports, or `signal_map` with dotted paths).
2. Dual issue: pass `nret=2`; signals must be packed per riscv-formal (channel i in bits [i*w +: w]) and
   `rvfi_order` must be unique and contiguous across channels.
3. Same memory image + reset PC in RTL and Spike; end the program with `ebreak`.
4. If the core already passes riscv-formal checks, its RVFI is very likely usable as is.
