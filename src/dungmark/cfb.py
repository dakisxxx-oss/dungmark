"""Compound File Binary reader for Outlook ``.msg`` property streams.

This is the MS-CFB subset dungmark needs: the header, FAT, mini FAT, and
directory. It does not write compound files and it does not follow items
past a fixed chain length.
"""

from __future__ import annotations

from dataclasses import dataclass

_SIGNATURE = bytes.fromhex("D0CF11E0A1B11AE1")
_ENDOFCHAIN = 0xFFFFFFFE
_FREESECT = 0xFFFFFFFF
_MAX_CHAIN = 100_000


class CfbError(ValueError):
    """The bytes are not a readable compound file."""


@dataclass
class _Entry:
    name: str
    obj_type: int
    left: int
    right: int
    child: int
    start: int
    size: int


def is_compound(data: bytes) -> bool:
    return data.startswith(_SIGNATURE)


def read_streams(data: bytes) -> dict[str, bytes]:
    """Return ``{path: bytes}``. Paths start with the root entry name."""
    if not is_compound(data):
        raise CfbError("not a compound file")
    if len(data) < 512:
        raise CfbError("compound file header is truncated")
    sector_shift = _u16(data, 0x1E)
    mini_shift = _u16(data, 0x20)
    if sector_shift not in {9, 12} or mini_shift < 1 or mini_shift > 12:
        raise CfbError("unsupported compound file sector size")
    sector_size = 1 << sector_shift
    mini_size = 1 << mini_shift
    dir_start = _u32(data, 0x30)
    mini_cutoff = _u32(data, 0x38)
    mini_fat_start = _u32(data, 0x3C)
    mini_fat_count = _u32(data, 0x40)
    difat_start = _u32(data, 0x44)
    difat_count = _u32(data, 0x48)
    if mini_cutoff > 1_048_576:
        raise CfbError("compound file mini-stream cutoff is not usable")

    fat_sectors = _difat(data, sector_size, difat_start, difat_count)
    fat = _table(data, sector_size, fat_sectors)
    entries = _directory(data, sector_size, fat, dir_start)
    if not entries:
        raise CfbError("compound file has no directory")
    mini_fat = _table(data, sector_size, _chain(fat, mini_fat_start)[:mini_fat_count] if mini_fat_count else [])
    mini_stream = _regular(data, sector_size, fat, entries[0].start, entries[0].size)

    streams: dict[str, bytes] = {}

    def walk(sid: int, prefix: str) -> None:
        if sid < 0 or sid >= len(entries):
            return
        entry = entries[sid]
        path = entry.name if not prefix else f"{prefix}/{entry.name}"
        if entry.obj_type == 2:
            streams[path] = _stream(data, sector_size, fat, mini_stream, mini_size, mini_fat, mini_cutoff, entry)
        child_prefix = path if entry.obj_type != 5 else entry.name
        for child in _children(entries, sid):
            walk(child, child_prefix if entry.obj_type == 5 else path)

    walk(0, "")
    return streams


def _difat(data: bytes, sector_size: int, start: int, count: int) -> list[int]:
    entries: list[int] = []
    for index in range(109):
        value = _u32(data, 0x4C + 4 * index)
        if value == _FREESECT:
            break
        entries.append(value)
    current = start
    seen: set[int] = set()
    steps = 0
    while count and current < 0xFFFFFFFA and steps < count and current not in seen:
        seen.add(current)
        steps += 1
        blob = _sector(data, sector_size, current)
        values = [_u32(blob, offset) for offset in range(0, len(blob), 4)]
        entries.extend(value for value in values[:-1] if value != _FREESECT)
        current = values[-1] if values else _ENDOFCHAIN
    return entries


def _table(data: bytes, sector_size: int, sectors: list[int]) -> list[int]:
    table: list[int] = []
    for sector in sectors:
        blob = _sector(data, sector_size, sector)
        table.extend(_u32(blob, offset) for offset in range(0, len(blob), 4))
    return table


def _directory(data: bytes, sector_size: int, fat: list[int], start: int) -> list[_Entry]:
    blob = _regular_chain(data, sector_size, fat, start)
    entries: list[_Entry] = []
    for offset in range(0, len(blob) - 127, 128):
        raw = blob[offset : offset + 128]
        name_len = _u16(raw, 64)
        if name_len >= 2:
            name = raw[: name_len - 2].decode("utf-16le", errors="replace")
        else:
            name = ""
        entries.append(
            _Entry(
                name=name,
                obj_type=raw[66],
                left=_u32(raw, 68),
                right=_u32(raw, 72),
                child=_u32(raw, 76),
                start=_u32(raw, 116),
                size=_u64(raw, 120) & 0xFFFFFFFFFFFFFFFF,
            )
        )
    return entries


def _children(entries: list[_Entry], sid: int) -> list[int]:
    found: list[int] = []
    seen: set[int] = set()

    def walk(node: int) -> None:
        if node >= 0xFFFFFFF0 or node >= len(entries) or node in seen or len(seen) > _MAX_CHAIN:
            return
        seen.add(node)
        walk(entries[node].left)
        found.append(node)
        walk(entries[node].right)

    if 0 <= sid < len(entries):
        walk(entries[sid].child)
    return found


def _stream(
    data: bytes,
    sector_size: int,
    fat: list[int],
    mini_stream: bytes,
    mini_size: int,
    mini_fat: list[int],
    mini_cutoff: int,
    entry: _Entry,
) -> bytes:
    if entry.size == 0:
        return b""
    if entry.obj_type != 5 and entry.size < mini_cutoff:
        return _mini(mini_stream, mini_size, mini_fat, entry.start, entry.size)
    return _regular(data, sector_size, fat, entry.start, entry.size)


def _regular(data: bytes, sector_size: int, fat: list[int], start: int, size: int) -> bytes:
    if size <= 0 or start >= 0xFFFFFFFA:
        return b""
    return _regular_chain(data, sector_size, fat, start)[:size]


def _regular_chain(data: bytes, sector_size: int, fat: list[int], start: int) -> bytes:
    return b"".join(_sector(data, sector_size, sector) for sector in _chain(fat, start))


def _mini(stream: bytes, mini_size: int, mini_fat: list[int], start: int, size: int) -> bytes:
    parts: list[bytes] = []
    got = 0
    for sector in _chain(mini_fat, start):
        offset = sector * mini_size
        parts.append(stream[offset : offset + mini_size])
        got += mini_size
        if got >= size:
            break
    return b"".join(parts)[:size]


def _chain(table: list[int], start: int) -> list[int]:
    if start >= 0xFFFFFFFA:
        return []
    found: list[int] = []
    seen: set[int] = set()
    current = start
    while current < 0xFFFFFFFA:
        if current in seen or len(found) > _MAX_CHAIN:
            raise CfbError("compound file sector chain is too long or repeats")
        if current >= len(table) and found:
            break
        seen.add(current)
        found.append(current)
        current = table[current] if current < len(table) else _ENDOFCHAIN
    return found


def _sector(data: bytes, sector_size: int, sector: int) -> bytes:
    offset = (sector + 1) * sector_size
    if offset < 0 or offset > len(data):
        raise CfbError("compound file sector is outside the file")
    return data[offset : offset + sector_size]


def _u16(data: bytes, offset: int) -> int:
    return int.from_bytes(data[offset : offset + 2], "little")


def _u32(data: bytes, offset: int) -> int:
    return int.from_bytes(data[offset : offset + 4], "little")


def _u64(data: bytes, offset: int) -> int:
    return int.from_bytes(data[offset : offset + 8], "little")
