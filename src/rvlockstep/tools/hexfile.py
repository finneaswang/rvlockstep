"""ELF -> $readmemh word hex file (32-bit little-endian words).  Usage: elf out.hex base size"""
import sys

from ..elf import load_elf


def elf_to_hex(elf: str, out: str, base: int, size: int) -> None:
    img = load_elf(elf).flat_image(base, size)
    with open(out, "w") as f:
        for i in range(0, len(img), 4):
            f.write(f"{int.from_bytes(img[i:i + 4], 'little'):08x}\n")


if __name__ == "__main__":
    elf_to_hex(sys.argv[1], sys.argv[2], int(sys.argv[3], 0), int(sys.argv[4], 0))
