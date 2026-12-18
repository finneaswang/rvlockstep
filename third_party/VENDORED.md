# Vendored sources

- `riscv-isa-sim/`: Spike, https://github.com/riscv-software-src/riscv-isa-sim
  commit 1d1fdefd17e5fae0f399c2f6ab716cd8c9bb92d8 (2026-12-04), with the berkeley-softfloat-3 submodule
  at afdc157e71f0d97508301ac0965defead49c679b. BSD-3-Clause (see its LICENSE). Unmodified.
  Spike's C++ API changes between commits, so rvlockstep pins one commit per release.
