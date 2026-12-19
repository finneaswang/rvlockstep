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

---

# Round 4: fixes after the independent review (2026-12-19)

An independent review of `round3` (by a different model, read-only) found two high-severity
problems and several medium ones. This section says what was changed for each, what was re-run,
and what was left as a known limit.

## Fixed

| Finding | Change |
|---|---|
| H1: a crash in the example test body was recorded as a pass | `examples/common/rvls_example.py` starts every run as `error` and sets `pass` only when `Lockstep.run()` returns with at least one retirement; setup errors (bad ELF, unknown stop symbol) are inside the same `try`. `mutation_suite.py` also requires make exit code 0 and cocotb's own `FAIL=0` (cocotb 1.x makefiles exit 0 on a failing test). Checked by hand: `RVLS_STOP=no_such_symbol` now records `error: KeyError`. |
| H2: CI paired cocotb 2 with apt Verilator 5.020 | CI pins `cocotb<2` and installs Verilator and the RISC-V gcc before the unit tests. |
| `stop_on_ebreak` trusted the DUT's instruction word | The stop needs Spike's instruction at its PC to be `ebreak`/`c.ebreak` too. |
| CSR compare was one-directional | A Spike CSR write the DUT doesn't report is now a mismatch, as is a DUT write Spike didn't make; unknown CSR names raise. |
| Interrupts were trusted from the DUT | New `irq_lines`: an `rvfi_intr` with no interrupt line up is `SPURIOUS INTERRUPT`; a line pending and enabled (`mie` and `mstatus.MIE`) for more than `irq_latency` retirements is `INTERRUPT NOT TAKEN`; a handler Spike would not enter is `INTERRUPT ENTRY DIVERGES`. Wired into the Ibex (`irq_timer` input) and rv32i-cpu (`mtip`) examples. |
| MMIO replay queue could desync | Values are pushed only for loads; a DUT value Spike never loads, or a Spike load from a device region with no DUT value, is a mismatch. Overlapping MMIO/RAM regions raise. |
| `mret`/`sret` exempt from the pc_wdata check for every core | Now opt-in (`xret_pc_wdata=False`), used only by the Ibex example. |
| No tests for `Lockstep.run` | `tests/test_lockstep_run.py`: 13 tests drive `run()` with a scripted RVFI monitor built from a golden Spike run (stop, wrong rd, order gap, wrong pc_wdata, stall, interrupt followed / spurious / lost / no line info, MMIO replayed / missing / overlapping). |
| Mutation suite counted stalls as kills; clean control used a different build config | A kill is a reported divergence only; clean controls run in each mutant's build configuration, and mutants whose control fails are `NOT RUN`. |
| Also | x0 written with a non-zero value; `rd` or a store on a trapping retirement (both trapped); compressed-insn compare masks only when Spike's insn is compressed. |
| README overclaims | Removed "CI on every push", "every claim is reproducible" and "Python 3.9+"; says what was tested. Notes that `examples/rv32i-cpu` needs access to a private repository. |
| NOTICE | libfdt (GPL-2.0-or-later OR BSD-2-Clause, used under BSD-2-Clause) and pybind11 (BSD-3-Clause, license text added) listed; "Three" Ibex bugs corrected to five; `pyproject.toml` license expression lists the bundled licenses. |

## Re-measured after the fixes

Same machine as above (Ubuntu 24.04, 4 vCPU), 2026-12-19, cocotb 1.9.2, after all the changes
in this section:

- Unit tests: 26 pass (13 new `Lockstep.run` tests, 3 new comparator tests).
- PicoRV32 + Ibex mutation suite (Verilator 5.020): clean controls 17/17, mutants 11/11 killed,
  every kill a real divergence (e.g. Ibex `ECALL` now caught by `traps` at #24 on the `mcause`
  read; `IRQCAUSE` at #147 as `INTERRUPT ENTRY DIVERGES`). Ibex `irq_timer` passes with the new
  `irq_lines` check on (4 interrupts).
- rv32i-cpu (`dd512be`, Verilator 5.054), its own 16-bug set: clean controls 33/33 in the mutants'
  build configurations; 15/16 killed, bug 9 survives (timing-only, as before). Bugs 13 and 14 are
  now caught by `traps` (#8, #128).
- rv32i-cpu clean matrix, width 1/2 × with/without C, 94 runs (basic, sort, muldiv, randm1–2,
  memstress, rand1–10, and with C sort_imc and randc1–10, plus traps and irq_clint): 94/94 pass,
  399,956 retirements compared; irq_clint takes 4 interrupts under the `irq_lines` check.
- The H1 fix by hand: a run with an unknown stop symbol records `error`, not `pass`.
- sdist builds with the new license metadata (`License-Expression: Apache-2.0 AND BSD-3-Clause AND
  BSD-2-Clause`, pybind11 license file included). The wheel was not rebuilt in this round.

One false start, recorded so nobody repeats it: running two suites at once in the same example
directory made them overwrite each other's `results.xml`, which showed up as "no result" errors
(and, before the H1 fix, could have shown up as passes). The numbers above are from runs one at a
time.

## Known limits, not fixed

- **CSR compare on trapping retirements** is skipped: RVFI's CSR fields at a trap differ between
  cores and Spike's trap-entry writes would need a per-core model.
- **The deferred pc_wdata rule** stays (needed for rv32i-cpu, which reports the handler address as
  `pc_wdata` of the instruction before an interrupt). A wrong next-PC that happens to equal the
  handler address on the instruction right before an interrupt would still be hidden.
- **Interrupt latency** (on which instruction boundary the interrupt is taken) is taken from the
  DUT; only spurious entries and interrupts held off past `irq_latency` are caught. The
  lost-interrupt check reads `mstatus.MIE` only, so it assumes M-mode.
- **Volatile CSRs and MMIO values are trusted** from the DUT: a wrong `cycle`, `time` or device
  value is outside the check.
- **macOS and CI**: still never built or run. The Actions run is blocked by the repository's
  billing state, not by the workflow.
- cocotb 2 was not run over the full mutation suite (only the round 3 spot checks), and not
  re-run after the round 4 changes.
- Running two example runs in parallel in the same example directory is not supported (shared
  `results.xml`).
