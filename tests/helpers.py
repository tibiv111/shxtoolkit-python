# Copyright (c) 2026 Tibor Váncza
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was
# not distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""Build small SHX files in memory for the tests (shapes, unifont and big font layouts)."""
from __future__ import annotations

import struct
from typing import Iterable, List, Optional, Sequence, Tuple

GlyphDef = Tuple[int, str, Sequence[int]]  # (code, name, specification bytes incl. the final 0)

PEN_DOWN, PEN_UP, DIV, MUL, PUSH, POP, SUB, XY, XYS, OCT, FRAC, BULGE, BULGES, SKIP = range(1, 15)


def vec(length: int, direction: int) -> int:
    return (length << 4) | direction


def s8(v: int) -> int:
    return v & 0xFF


def shapes_font(glyphs: Iterable[GlyphDef], info: Optional[Sequence[int]] = (10, 2, 0, 0),
                name: str = "TEST", version: str = "1.0", first: Optional[int] = None) -> bytes:
    """A shapes file; info (above, below, modes, 0) becomes glyph 0 unless None."""
    records: List[GlyphDef] = ([(0, name, list(info))] if info is not None else []) + list(glyphs)
    bodies = [(code, nm.encode("latin-1") + b"\x00" + bytes(spec)) for code, nm, spec in records]
    header = f"AutoCAD-86 shapes {version}\r\n\x1a".encode("latin-1")
    first = min(c for c, _ in bodies) if first is None else first
    out = bytearray(header + struct.pack("<hhh", first, max(c for c, _ in bodies), len(bodies)))
    for code, body in bodies:
        out += struct.pack("<hh", code, len(body))
    for _, body in bodies:
        out += body
    return bytes(out)


def unifont(glyphs: Iterable[GlyphDef], info: Sequence[int] = (10, 2, 0, 0, 0, 0), name: str = "UTEST") -> bytes:
    """A unifont: uint32 count (incl. the info record), uint16 info length, info, then records."""
    info_body = name.encode("latin-1") + b"\x00" + bytes(info)
    glyphs = list(glyphs)
    out = bytearray(b"AutoCAD-86 unifont 1.0\r\n\x1a")
    out += struct.pack("<IH", len(glyphs) + 1, len(info_body)) + info_body
    for code, nm, spec in glyphs:
        body = nm.encode("latin-1") + b"\x00" + bytes(spec)
        out += struct.pack("<HH", code, len(body)) + body
    return bytes(out)


def bigfont(glyphs: Iterable[Tuple[bytes, str, Sequence[int]]], info: Sequence[int] = (10, 2, 0, 0),
            ranges: Sequence[Tuple[int, int]] = ((0x81, 0x9F),), name: str = "BTEST",
            empty_slots: int = 0) -> bytes:
    """A big font. Glyph codes are given as the two stored bytes, e.g. b'\\xbf\\x85' or b'A\\x00'."""
    entries = [(b"\x00\x00", name, list(info))] + list(glyphs)
    head = bytearray(b"AutoCAD-86 bigfont 1.0\r\n\x1a")
    n = len(entries) + empty_slots
    head += struct.pack("<hhh", 8, n, len(ranges))
    for a, b in ranges:
        head += struct.pack("<hh", a, b)
    index_start = len(head)
    data_start = index_start + 8 * n
    index, data = bytearray(), bytearray()
    for code_bytes, nm, spec in entries:
        body = nm.encode("latin-1") + b"\x00" + bytes(spec)
        index += code_bytes + struct.pack("<hi", len(body), data_start + len(data))
        data += body
    index += b"\x00" * 8 * empty_slots
    return bytes(head + index + data)
