# Review notes: branch `round3`

For an independent reviewer. This branch was written by an AI coding agent; please don't take its
own summary as verification. Everything under "Measured" was run on one Linux x86_64 machine
(Ubuntu 24.04, 4 vCPU) on 2026-12-19; everything under "Not verified" was not run at all.

## What changed (vs `master` at ffeed54)

1. **Spike binding** (`src/rvlockstep/_spike.cpp`): `ReplayDevice` (MMIO regions whose loads return
   values pushed from the DUT's RVFI), `set_mip` (backdoor), `set_csr`, `mmio_unreplayed`;
   `get_csr` and `mcause` masked to XLEN.
2. **Reference** (`reference.py`): `SpikeRef(mmio=...)`, `push_mmio_load`, `set_csr`, `set_mip`,
   `take_interrupt(bits)`, ELF symbols kept on the ref.
3. **Lockstep** (`lockstep.py`): `stop_pc` (address or symbol), `stop_on_halt`, `interrupts`,
   `volatile_csrs`, `on_trap`; interrupt entry via `rvfi_intr`; MMIO push before each step;
   pc_wdata-only mismatches deferred one retirement (accepted only if the next retirement is an
   interrupt entry at that address).
4. **Comparator** (`compare.py`): `VOLATILE_CSRS`, `csr_read_number`, `XRET` exempt from the
   pc_wdata check, `accept()` split out of `check()`.
5. **Examples**: shared test body and programs in `examples/common/`; Ibex harness gets an
   `irq_timer` input; two new Ibex mutants (`RVLS_BUG_IBEX_ECALL`, `RVLS_BUG_IBEX_IRQCAUSE`);
   PicoRV32 trap programs; new `examples/rv32i-cpu/` harness (that core's RTL is not vendored).
6. **`examples/mutation_suite.py`**, **`.github/workflows/ci.yml`**, **`CONTRIBUTING.md`**,
   README sections "Current limits", "How this was built", option list; `setup.py` Darwin link
   flags; cocotb pin relaxed to `>=1.8,<3`.

## Measured (commands are in README / docs/NOTES.md)

- Unit tests: 10 pass (`python -m pytest tests`), including MMIO replay, interrupt entry, masked
  interrupt, compressed-insn width, CSR decode. Also passed from a freshly built wheel in a new venv.
- Mutation suite, PicoRV32 + Ibex, Verilator 5.020, cocotb 1.9.2: 17 clean runs pass, 11/11
  mutants killed (`python examples/mutation_suite.py picorv32 ibex`).
- rv32i-cpu (`dd512be`), Verilator 5.054, cocotb 1.9.2: clean programs pass at width 1/2 with and
  without C; its own 16-bug set: 15/16 killed, bug 9 is timing-only (see NOTES).
- cocotb 2.1.0 + Verilator 5.054: PicoRV32 sort/trap_halt, Ibex sort/traps/irq_timer,
  rv32i-cpu width-2 sort/traps/irq_clint pass with no library change.
- Speed: see NOTES "Round 3 / Speed".

## Not verified

- **macOS**: the `-force_load` link path has never been compiled. The CI macOS job never ran.
- **CI**: the first Actions run did not start (GitHub billing message on the private repo), so
  the workflow file itself is untested, including the apt package names and the build cache.
- cocotb 2 with Verilator 5.020 (not possible: cocotb 2 requires 5.036+); cocotb 2 was not run
  over the full mutation suite, only the runs listed above.
- `rvfi_csr_*` comparison on real RTL (still unit-tested only).
- NRET=2 with traps/interrupts on the second channel: rv32i-cpu only issues ALU ops in slot 1, so
  traps and interrupts were only ever on channel 0.
- Interrupts other than the machine timer; nested interrupts; WFI.
- The deferred pc_wdata rule could hide a real wrong-next-pc bug on the instruction just before an
  interrupt entry if the DUT's wrong pc_wdata happens to equal the handler address. Judge whether
  that trade-off is acceptable.

## Things worth a hard look

- `Lockstep.run`: ordering of deferred check, interrupt entry, stop conditions and MMIO push.
- `take_interrupt`: relies on Spike taking the pending interrupt at the start of `step(1)` without
  retiring an instruction, and on our `trapped` flag (minstret unchanged).
- `ReplayDevice::load` byte alignment when RVFI reports word-aligned vs byte addresses.
- Volatile CSR copy: only applied when Spike also wrote that rd.
