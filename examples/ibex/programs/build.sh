#!/bin/sh
# Build Ibex test programs into build/*.elf and build/*.hex.  Needs riscv64-unknown-elf-gcc.
# Sources are shared with the PicoRV32 example; only the link address differs.
# sort_imc and muldiv use rv32imc (compressed + M extension).
set -e
here=$(cd "$(dirname "$0")" && pwd)
src=$here/../../picorv32/programs
out=${1:-$here/../build}
mkdir -p "$out"
FLAGS="-mabi=ilp32 -nostdlib -nostartfiles -ffreestanding -O2 -Wl,-z,max-page-size=16 -Wl,--no-warn-rwx-segments -T $here/link.ld"
CC="riscv64-unknown-elf-gcc -march=rv32i $FLAGS"
CCMC="riscv64-unknown-elf-gcc -march=rv32imc $FLAGS"
$CC "$src/basic.S" -o "$out/basic.elf"
$CC "$src/crt0.S" "$src/sort.c" -o "$out/sort.elf"
CSR="riscv64-unknown-elf-gcc -march=rv32i_zicsr $FLAGS"
$CSR "$here/../../common/traps.S" -o "$out/traps.elf"
$CSR "$here/../../common/irq_timer.S" -o "$out/irq_timer.elf"
$CCMC "$src/crt0.S" "$src/sort.c" -o "$out/sort_imc.elf"
$CCMC "$src/crt0.S" "$here/muldiv.c" -o "$out/muldiv.elf"
for seed in 1 2 3 4 5 6 7 8 9 10; do
  python3 "$src/gen_random.py" $seed 2000 "$out/rand$seed.S"
  $CC "$out/rand$seed.S" -o "$out/rand$seed.elf"
  python3 "$src/gen_random.py" $seed 2000 "$out/randc$seed.S" --imc
  $CCMC "$out/randc$seed.S" -o "$out/randc$seed.elf"
done
for elf in "$out"/*.elf; do
  python3 -m rvlockstep.tools.hexfile "$elf" "${elf%.elf}.hex" 0x80000000 0x10000
done
