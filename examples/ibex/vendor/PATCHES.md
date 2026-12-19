# Local changes to the vendored Ibex RTL

Vendored from lowRISC Ibex (Apache-2.0, see LICENSE) at the commit in IBEX_COMMIT. The file
set is what `fusesoc --cores-root=. run --target=sim --setup lowrisc:ibex:ibex_simple_system`
(fusesoc 2.4.3) copies into its build tree, minus the simple_system top, tracer and C++ DPI parts.

The only edits are five `ifdef`-guarded bugs used to test rvlockstep. With no `RVLS_BUG_*`
define the RTL is unchanged.

| define | file | effect |
|---|---|---|
| RVLS_BUG_IBEX_SRA | ibex_alu.sv | `sra`/`srai` fill with bit 30 instead of bit 31 |
| RVLS_BUG_IBEX_CLWSP | ibex_compressed_decoder.sv | `c.lwsp` loses offset bit 5 |
| RVLS_BUG_IBEX_DIVZERO | ibex_multdiv_fast.sv | `div`/`divu` by zero return 0x7fffffff instead of all ones |
| RVLS_BUG_IBEX_ECALL | ibex_controller.sv | `ecall` in M-mode reports mcause 8 (U-mode ecall) instead of 11 |
| RVLS_BUG_IBEX_IRQCAUSE | ibex_controller.sv | timer interrupt reported as a software interrupt (cause 3, wrong vector) |
