"""Writes compound files (MS-CFB version 3), the container of `vbaProject.bin` and `.xls`.

Field values and their sources: docs/REFERENCES.md, "Synthetic legacy estate".
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field

SECTOR = 512
MINI_SECTOR = 64
MINI_CUTOFF = 4096
FREE, END, FAT_SECTOR = 0xFFFFFFFF, 0xFFFFFFFE, 0xFFFFFFFD
STORAGE, STREAM, ROOT = 1, 2, 5
HEADER_FAT_SECTORS = 109

type Tree = dict[str, bytes | Tree]


@dataclass(slots=True)
class _Entry:
    name: str
    kind: int
    data: bytes = b""
    children: list[int] = field(default_factory=list)
    left: int = FREE
    right: int = FREE
    child: int = FREE
    start: int = END
    size: int = 0


def _order(name: str) -> tuple[int, str]:
    return len(name), name.upper()


def _flatten(tree: Tree) -> list[_Entry]:
    entries = [_Entry("Root Entry", ROOT)]

    def add(parent: int, content: Tree) -> None:
        for name in sorted(content, key=_order):
            value = content[name]
            number = len(entries)
            entries[parent].children.append(number)
            if isinstance(value, bytes):
                entries.append(_Entry(name, STREAM, value, size=len(value)))
            else:
                entries.append(_Entry(name, STORAGE))
                add(number, value)

    add(0, tree)
    for entry in entries:
        entry.child = _balance(entries, entry.children)
    return entries


def _balance(entries: list[_Entry], numbers: list[int]) -> int:
    """Link sorted siblings as a balanced binary tree and return its top."""
    if not numbers:
        return FREE
    middle = len(numbers) // 2
    top = numbers[middle]
    entries[top].left = _balance(entries, numbers[:middle])
    entries[top].right = _balance(entries, numbers[middle + 1 :])
    return top


def _padded(data: bytes, size: int) -> bytes:
    return data + bytes(-len(data) % size)


def _chain(first: int, count: int) -> list[int]:
    return [*range(first + 1, first + count), END] if count else []


def compound_file(tree: Tree) -> bytes:
    """Return a compound file with the given storages (dicts) and streams (bytes)."""
    entries = _flatten(tree)
    mini_stream, mini_fat = b"", list[int]()
    body, fat = b"", list[int]()

    def store(data: bytes) -> int:
        nonlocal body
        padded = _padded(data, SECTOR)
        first = len(fat)
        fat.extend(_chain(first, len(padded) // SECTOR))
        body += padded
        return first if data else END

    for entry in entries:
        if entry.kind != STREAM or not entry.data:
            continue
        if entry.size >= MINI_CUTOFF:
            entry.start = store(entry.data)
        else:
            padded = _padded(entry.data, MINI_SECTOR)
            entry.start = len(mini_fat)
            mini_fat.extend(_chain(entry.start, len(padded) // MINI_SECTOR))
            mini_stream += padded
    entries[0].start, entries[0].size = store(mini_stream), len(mini_stream)
    mini_bytes = b"".join(struct.pack("<I", value) for value in mini_fat)
    mini_count = -(-len(mini_bytes) // SECTOR)
    first_mini = store(mini_bytes + b"\xff" * (-len(mini_bytes) % SECTOR))
    directory = b"".join(_directory_entry(entry) for entry in entries)
    empty = _directory_entry(None)
    directory += empty * (-len(entries) % (SECTOR // len(empty)))
    first_directory = store(directory)

    per_sector = SECTOR // 4
    fat_count = 1
    while fat_count * per_sector < len(fat) + fat_count:
        fat_count += 1
    if fat_count > HEADER_FAT_SECTORS:
        raise ValueError("The file is too large for this writer.")
    fat_numbers = list(range(len(fat), len(fat) + fat_count))
    fat += [FAT_SECTOR] * fat_count
    fat += [FREE] * (-len(fat) % per_sector)
    body += struct.pack(f"<{len(fat)}I", *fat)

    header = bytes.fromhex("D0CF11E0A1B11AE1") + bytes(16)
    header += struct.pack("<HHHHH6x", 0x3E, 3, 0xFFFE, 9, 6)
    header += struct.pack("<III4xI", 0, fat_count, first_directory, MINI_CUTOFF)
    header += struct.pack("<IIII", first_mini, mini_count, END, 0)
    header += struct.pack(
        f"<{HEADER_FAT_SECTORS}I", *fat_numbers, *[FREE] * (HEADER_FAT_SECTORS - fat_count)
    )
    return header + body


def _directory_entry(entry: _Entry | None) -> bytes:
    if entry is None:
        return bytes(68) + struct.pack("<III", FREE, FREE, FREE) + bytes(48)
    name = entry.name.encode("utf-16-le")
    black = 1
    start = 0 if entry.kind == STORAGE else entry.start
    return (
        name.ljust(64, b"\0")
        + struct.pack("<HBB", len(name) + 2, entry.kind, black)
        + struct.pack("<III", entry.left, entry.right, entry.child)
        + bytes(16 + 4 + 8 + 8)  # class id, state bits, times
        + struct.pack("<IQ", start, entry.size)
    )
