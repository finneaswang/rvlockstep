#!/bin/sh
# Build rv32i-cpu test programs into build/*.elf and build/*.hex (one byte per line, the
# format of the core's IMEM/DMEM). Sources are shared with the PicoRV32 and Ibex examples.
set -e
here=$(cd "$(dirname "$0")" && pwd)
pico=$here/../../picorv32/programs
ibex=$here/../../ibex/programs
out=${1:-$here/../build}
mkdir -p "$out"
FLAGS="-mabi=ilp32 -nostdlib -nostartfiles -ffreestanding -O2 -Wl,-z,max-page-size=16 -Wl,--no-warn-rwx-segments -T $here/link.ld"
CC="riscv64-unknown-elf-gcc -march=rv32i_zicsr $FLAGS"
CCM="riscv64-unknown-elf-gcc -march=rv32im_zicsr $FLAGS"
CCMC="riscv64-unknown-elf-gcc -march=rv32imc_zicsr $FLAGS"
$CC "$pico/basic.S" -o "$out/basic.elf"
$CC "$pico/crt0.S" "$pico/sort.c" -o "$out/sort.elf"
$CC "$here/../../common/traps.S" -o "$out/traps.elf"
$CC "$pico/crt0.S" "$here/../../common/memstress.c" -o "$out/memstress.elf"
$CC "$here/../../common/irq_clint.S" -o "$out/irq_clint.elf"
$CCM "$pico/crt0.S" "$ibex/muldiv.c" -o "$out/muldiv.elf"
$CCMC "$pico/crt0.S" "$pico/sort.c" -o "$out/sort_imc.elf"
for seed in 1 2 3 4 5 6 7 8 9 10; do
  python3 "$pico/gen_random.py" $seed 2000 "$out/rand$seed.S"
  $CC "$out/rand$seed.S" -o "$out/rand$seed.elf"
  python3 "$pico/gen_random.py" $seed 2000 "$out/randm$seed.S" --imc
  $CCM "$out/randm$seed.S" -o "$out/randm$seed.elf"   # same M-extension stream, no compression
  python3 "$pico/gen_random.py" $seed 2000 "$out/randc$seed.S" --imc
  $CCMC "$out/randc$seed.S" -o "$out/randc$seed.elf"
done
for elf in "$out"/*.elf; do
  python3 -m rvlockstep.tools.hexfile "$elf" "${elf%.elf}.hex" 0x0 0x10000 --bytes
done
