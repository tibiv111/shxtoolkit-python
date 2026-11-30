# Copyright (c) 2026 Tibor Váncza
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was
# not distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""Reading .shx files the way SHX Viewer 1.1 reads them.

Covers signature detection, the three record layouts (shapes, unifont, big font incl. extended
big fonts), lookups, the glyph count the viewer shows and the font information record. Malformed
data never raises after the signature check: this module records a problem instead and carries on.
"""
from __future__ import annotations

import struct
from dataclasses import dataclass
from typing import Iterator, List, Optional

SHAPES = "shapes"
UNIFONT = "unifont"
BIGFONT = "bigfont"

DEFAULT_REFERENCE_SIZE = 16.0  # width/height reference before any font info is read


class ShxFormatError(ValueError):
    """The data is not an SHX file the viewer would open."""


@dataclass(frozen=True)
class Glyph:
    """One shape record: a NUL-terminated name followed by its specification bytes."""

    code: int          # shapes/unifont: shape number; big font: the two stored bytes, byte-swapped
    name: str
    spec: bytes        # specification bytes, bounded by the stored record length
    data_offset: int   # file offset of the first specification byte
    record_length: int  # stored record length (name + NUL + specification)


@dataclass
class FontInfo:
    """Values from the font-information record (glyph 0)."""

    present: bool = False
    name: str = ""
    above: int = 0
    below: int = 0
    modes: int = 0
    width_ref: float = DEFAULT_REFERENCE_SIZE   # width of the Detail View cell box; extended subshape scaling
    height_ref: float = DEFAULT_REFERENCE_SIZE  # height of the same
    extended: bool = False                      # 5-byte record of an extended big font (height, 0, modes, width, 0)


@dataclass(frozen=True)
class _Entry:
    code: int
    record_offset: int
    record_length: int
    valid: bool


def detect_kind(data: bytes) -> Optional[str]:
    """Return SHAPES, UNIFONT or BIGFONT, or None. The comparison ignores letter case."""
    if len(data) < 11 or data[:11].lower() != b"autocad-86 ":
        return None
    if len(data) >= 17 and data[11:17].lower() == b"shapes":
        return SHAPES
    if len(data) >= 18:
        word = data[11:18].lower()
        if word == b"unifont":
            return UNIFONT
        if word == b"bigfont":
            return BIGFONT
    return None


class ShxFont:
    """An SHX font as SHX Viewer sees it."""

    def __init__(self, data: bytes):
        kind = detect_kind(data)
        if kind is None:
            raise ShxFormatError("not an SHX file (no 'AutoCAD-86 shapes/unifont/bigfont' signature)")
        self.data = bytes(data)
        self.kind = kind
        self.problems: List[str] = []
        self._problem_set = set()  # fast duplicate check: corrupted headers can give thousands of problems
        self.info = FontInfo()
        self.first_number = 0      # shapes only
        self.last_number = 0       # shapes only
        self.declared_count = 0    # count field from the header
        self.ranges: List[tuple] = []  # big font escape ranges (start, end); not used for parsing
        self._entries: List[_Entry] = []
        if kind == SHAPES:
            self._parse_shapes()
        elif kind == UNIFONT:
            self._parse_unifont()
        else:
            self._parse_bigfont()
        self._first: dict = {}  # code -> its first entry: lookups follow the first matching entry
        for entry in self._entries:
            self._first.setdefault(entry.code, entry)
        if kind != SHAPES or self.first_number == 0:
            self._read_font_info()

    # ------------------------------------------------------------------ loading
    @classmethod
    def load(cls, path) -> "ShxFont":
        with open(path, "rb") as f:
            return cls(f.read())

    # ------------------------------------------------------------------ public API
    def lookup(self, code: int) -> Optional[Glyph]:
        """Find a glyph the way the viewer does (subshapes, text): the first matching entry wins."""
        entry = self._first.get(code & 0xFFFF)
        if entry is None or not entry.valid:
            return None
        return self._glyph(entry)

    def glyphs(self) -> Iterator[Glyph]:
        """All glyphs in the viewer's list order (code 0 and invalid entries are skipped)."""
        for entry in self._entries:
            if entry.code != 0 and entry.valid:
                yield self._glyph(entry)

    @property
    def viewer_count(self) -> int:
        """The glyph count SHX Viewer shows in its main window."""
        n = self.declared_count
        if self.kind == BIGFONT:
            return n - sum(1 for e in self._entries if e.code == 0 or not e.valid)
        if self.kind == SHAPES:
            return n - 1 if any(e.code == 0 for e in self._entries) else n
        # unifont: the first record is the font-info pseudo-record (code 0) in every real file
        return n - 1 if self._entries and self._entries[0].code == 0 else n

    @property
    def version(self) -> str:
        """The version text of the header line, e.g. '1.0' in 'AutoCAD-86 shapes 1.0'."""
        line = self.data[:40].split(b"\r", 1)[0].split(b"\n", 1)[0]
        parts = line.split()
        return parts[2].decode("latin-1") if len(parts) > 2 else ""

    def display_code(self, code: int) -> int:
        """The code as the viewer prints it (big fonts: two-byte codes swapped back)."""
        if self.kind == BIGFONT and code > 0xFF:
            return ((code & 0xFF) << 8) | (code >> 8)
        return code

    # ------------------------------------------------------------------ helpers
    def _problem(self, text: str) -> None:
        if text not in self._problem_set:
            self._problem_set.add(text)
            self.problems.append(text)

    def _i16(self, offset: int) -> int:
        if offset < 0 or offset + 2 > len(self.data):
            self._problem(f"header field at 0x{offset:x} lies past the end of the file")
            return 0
        return struct.unpack_from("<h", self.data, offset)[0]

    def _u16(self, offset: int) -> int:
        return self._i16(offset) & 0xFFFF

    def _i32(self, offset: int) -> int:
        if offset < 0 or offset + 4 > len(self.data):
            self._problem(f"header field at 0x{offset:x} lies past the end of the file")
            return 0
        return struct.unpack_from("<i", self.data, offset)[0]

    def _in_file(self, offset: int, length: int) -> bool:
        return 0 <= offset and length >= 0 and offset + length <= len(self.data)

    def _glyph(self, entry: _Entry) -> Glyph:
        start, end = entry.record_offset, entry.record_offset + entry.record_length
        nul = self.data.find(b"\x00", start, end)
        if nul < 0:
            self._problem(f"glyph {entry.code}: name has no NUL inside its record")
            nul = end
        name = self.data[start:nul].decode("latin-1")
        spec_start = min(nul + 1, end)
        return Glyph(entry.code, name, self.data[spec_start:end], spec_start, entry.record_length)

    # ------------------------------------------------------------------ layouts
    def _parse_shapes(self) -> None:
        self.first_number = self._i16(0x18)
        self.last_number = self._i16(0x1A)
        self.declared_count = n = self._i16(0x1C)
        offset = 0x1E + 4 * max(n, 0)
        for i in range(max(n, 0)):
            if 0x1E + 4 * i + 4 > len(self.data):
                self._problem("shapes: index ends before the declared count")
                break
            code = self._u16(0x1E + 4 * i)
            length = self._i16(0x20 + 4 * i)
            valid = self._in_file(offset, length)
            if not valid:
                self._problem(f"shape {code}: record lies outside the file")
            self._entries.append(_Entry(code, offset, length, valid))
            offset += length  # records follow each other by length, even a negative one

    def _parse_unifont(self) -> None:
        # The header holds a 32-bit record count (the info record included). The count SHX Viewer shows
        # comes from its low half, read as signed (kept for viewer_count); the records use the full count.
        self.declared_count = self._i16(0x19)
        n = self._i32(0x19) & 0xFFFFFFFF
        p = 0x1B  # the first record (font info) overlaps the count's high half, which is 0 below 65536
        for i in range(n):
            if p + 4 > len(self.data):
                self._problem("unifont: record stream ends before the declared count")
                break
            code = 0 if i == 0 else self._u16(p)
            length = self._i16(p + 2)
            valid = self._in_file(p + 4, length)
            if not valid:
                self._problem(f"unifont glyph {code}: record lies outside the file")
                self._entries.append(_Entry(code, p + 4, max(length, 0), False))
                break  # the next record position would be meaningless
            self._entries.append(_Entry(code, p + 4, length, True))
            p += 4 + length

    def _parse_bigfont(self) -> None:
        self.declared_count = n = self._i16(0x1B)
        nr = self._i16(0x1D)
        for i in range(max(nr, 0)):
            if 0x1F + 4 * i + 4 > len(self.data):
                self._problem("big font: range table ends before the declared count")
                break
            self.ranges.append((self._i16(0x1F + 4 * i), self._i16(0x21 + 4 * i)))
        index = 0x1F + 4 * max(nr, 0)
        size = len(self.data)
        for i in range(max(n, 0)):
            p = index + 8 * i
            if p + 8 > size:
                self._problem("big font: index ends before the declared count")
                break
            b0, b1 = self.data[p], self.data[p + 1]
            code = b0 if b1 == 0 else (b0 << 8) | b1
            length = self._i16(p + 2)
            offset = self._i32(p + 4)
            valid = ((length + offset) & 0xFFFFFFFF) <= size and self._in_file(offset, length)
            if not valid:
                self._problem(f"big font glyph {code}: record lies outside the file")
            self._entries.append(_Entry(code, offset, length, valid))

    def _read_font_info(self) -> None:
        glyph = self.lookup(0)
        if glyph is None:
            self._problem("no font-information record (code 0); SHX Viewer cannot open such a file")
            return
        p = glyph.data_offset
        raw = [self.data[p + i] if p + i < len(self.data) else 0 for i in range(4)]
        b0, b1, b2, b3 = raw
        info = self.info
        info.present = True
        info.name = glyph.name
        spec_length = len(glyph.spec)
        if spec_length < 4 and spec_length != 5:
            self._problem("font-information record is shorter than its 4 bytes")
        if spec_length == 5:  # extended big font: height, 0, modes, width, 0
            info.extended = True
            info.height_ref = float(b0 - 256 if b0 > 127 else b0)
            info.modes = b2
            info.width_ref = float(b3 - 256 if b3 > 127 else b3)
        elif b0 == 0:
            info.width_ref = info.height_ref = float(b1)
            info.below = b1  # above 0, below b1: AutoCAD uses this descent for bottom-justified text
        else:
            info.above, info.below, info.modes = b0, b1, b2
            info.width_ref = info.height_ref = float(b0)
