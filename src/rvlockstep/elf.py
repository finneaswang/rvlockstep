"""Minimal ELF loader: returns loadable segments and the entry point (no dependencies)."""
from __future__ import annotations

import struct
from dataclasses import dataclass
from pathlib import Path


@dataclass
class Segment:
    addr: int
    data: bytes


@dataclass
class Program:
    entry: int
    xlen: int
    segments: list[Segment]
    symbols: dict[str, int]

    def flat_image(self, base: int, size: int) -> bytes:
        """Return a zero-filled image of [base, base+size) with all segments placed."""
        img = bytearray(size)
        for seg in self.segments:
            off = seg.addr - base
            if off < 0 or off + len(seg.data) > size:
                raise ValueError(f"segment at {seg.addr:#x} does not fit in {base:#x}+{size:#x}")
            img[off:off + len(seg.data)] = seg.data
        return bytes(img)


def load_elf(path: str | Path) -> Program:
    raw = Path(path).read_bytes()
    if raw[:4] != b"\x7fELF":
        raise ValueError(f"{path} is not an ELF file")
    is64 = raw[4] == 2
    if raw[5] != 1:
        raise ValueError("only little-endian ELF is supported")
    if is64:
        (e_entry, e_phoff, e_shoff) = struct.unpack_from("<QQQ", raw, 24)
        e_phentsize, e_phnum, e_shentsize, e_shnum, e_shstrndx = struct.unpack_from("<HHHHH", raw, 54)
    else:
        (e_entry, e_phoff, e_shoff) = struct.unpack_from("<III", raw, 24)
        e_phentsize, e_phnum, e_shentsize, e_shnum, e_shstrndx = struct.unpack_from("<HHHHH", raw, 42)

    segments = []
    for i in range(e_phnum):
        off = e_phoff + i * e_phentsize
        if is64:
            p_type, _flags, p_offset, _vaddr, p_paddr, p_filesz, p_memsz = struct.unpack_from("<IIQQQQQ", raw, off)
        else:
            p_type, p_offset, _vaddr, p_paddr, p_filesz, p_memsz = struct.unpack_from("<IIIIII", raw, off)
        if p_type != 1 or p_memsz == 0:  # PT_LOAD
            continue
        data = raw[p_offset:p_offset + p_filesz] + bytes(p_memsz - p_filesz)
        segments.append(Segment(p_paddr, data))

    symbols: dict[str, int] = {}
    sections = []
    for i in range(e_shnum):
        off = e_shoff + i * e_shentsize
        if is64:
            sh = struct.unpack_from("<IIQQQQIIQQ", raw, off)
        else:
            sh = struct.unpack_from("<IIIIIIIIII", raw, off)
        sections.append(sh)
    for sh in sections:
        if sh[1] != 2:  # SHT_SYMTAB
            continue
        strtab = sections[sh[6]]
        str_off = strtab[4]
        entsize = 24 if is64 else 16
        for j in range(sh[5] // entsize):
            so = sh[4] + j * entsize
            if is64:
                st_name, _info, _other, _shndx, st_value, _size = struct.unpack_from("<IBBHQQ", raw, so)
            else:
                st_name, st_value, _size, _info, _other, _shndx = struct.unpack_from("<IIIBBH", raw, so)
            if st_name:
                end = raw.index(b"\0", str_off + st_name)
                symbols[raw[str_off + st_name:end].decode()] = st_value
    return Program(entry=e_entry, xlen=64 if is64 else 32, segments=segments, symbols=symbols)
