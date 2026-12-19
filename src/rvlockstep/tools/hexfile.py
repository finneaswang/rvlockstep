"""ELF -> $readmemh hex file.

Usage: python -m rvlockstep.tools.hexfile elf out.hex base size [--bytes]

Default output is one 32-bit little-endian word per line. ``--bytes`` writes one byte per line,
for RTL memories declared as ``logic [7:0] mem[...]``.
"""
import sys

from ..elf import load_elf


def elf_to_hex(elf: str, out: str, base: int, size: int, width: int = 32) -> None:
    img = load_elf(elf).flat_image(base, size)
    step = width // 8
    with open(out, "w") as f:
        for i in range(0, len(img), step):
            f.write(f"{int.from_bytes(img[i:i + step], 'little'):0{2 * step}x}\n")


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    elf_to_hex(args[0], args[1], int(args[2], 0), int(args[3], 0),
               8 if "--bytes" in sys.argv else 32)
