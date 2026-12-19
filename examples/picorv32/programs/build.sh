#!/bin/sh
# Build test programs into build/*.elf and build/*.hex.  Needs riscv64-unknown-elf-gcc.
set -e
here=$(cd "$(dirname "$0")" && pwd)
out=${1:-$here/../build}
mkdir -p "$out"
CC="riscv64-unknown-elf-gcc -march=rv32i -mabi=ilp32 -nostdlib -nostartfiles -ffreestanding -O2 -Wl,-z,max-page-size=16 -Wl,--no-warn-rwx-segments -T $here/link.ld"
$CC "$here/basic.S" -o "$out/basic.elf"
$CC "$here/crt0.S" "$here/sort.c" -o "$out/sort.elf"
$CC "$here/trap_halt.S" -o "$out/trap_halt.elf"
$CC "$here/misaligned.S" -o "$out/misaligned.elf"
for seed in 1 2 3 4 5 6 7 8 9 10; do
  python3 "$here/gen_random.py" $seed 2000 "$out/rand$seed.S"
  $CC "$out/rand$seed.S" -o "$out/rand$seed.elf"
done
for elf in "$out"/*.elf; do
  python3 -m rvlockstep.tools.hexfile "$elf" "${elf%.elf}.hex" 0x80000000 0x10000
done
