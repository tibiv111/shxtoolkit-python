# Copyright (c) 2026 Tibor Váncza
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was
# not distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""Windows ANSI code pages, converting exactly as Windows does (no best fit).

The tables ship with the package (``codepages/cpNNN.bin``), so the results are the same on every platform and
Python version. A table is read the first time its code page is used.

Table format (little-endian, the whole file compressed with raw DEFLATE):
    b"SHXCP1", u16 code page, u8 kind (1 = single-byte, 2 = double-byte), u8 0
    u16[256]   the character of each single byte; 0xFFFF: none; 0xFFFE: a lead byte
    for each lead byte, ascending: u16[256], the character of (lead, trail); 0xFFFF: none
    u32 n, then n x (u16 character, u16 bytes): where encoding differs from the first byte sequence that
        decodes to the character. bytes is a single byte (< 0x100), lead << 8 | trail, or 0xFFFF for none.
"""
from __future__ import annotations

import struct
import threading
import zlib
from pathlib import Path
from typing import Dict, Optional, Tuple, Union

# The Windows ANSI code pages: Thai, Japanese, Simplified Chinese, Korean, Traditional Chinese, Central European,
# Cyrillic, Western, Greek, Turkish, Hebrew, Arabic, Baltic, Vietnamese, Korean (Johab).
SUPPORTED = (874, 932, 936, 949, 950, 1250, 1251, 1252, 1253, 1254, 1255, 1256, 1257, 1258, 1361)
_NONE, _LEAD = 0xFFFF, 0xFFFE
_FOLDER = Path(__file__).with_name("codepages")
_cache: Dict[int, "CodePage"] = {}
_lock = threading.Lock()


def code_page_number(value: Union[int, str]) -> int:
    """The number of a code page given as a number or a name: 932, "932", "cp932", "ANSI_932" (AutoCAD's
    DWGCODEPAGE form), "windows-1252"."""
    if isinstance(value, bool):
        raise ValueError(f"not a code page: {value!r}")
    if isinstance(value, int):
        number = value
    else:
        text = str(value).strip().lower()
        for prefix in ("ansi_", "windows-", "cp"):
            if text.startswith(prefix):
                text = text[len(prefix):]
                break
        if not text.isascii() or not text.isdigit():
            raise ValueError(f"not a code page: {value!r}")
        number = int(text)
    if number not in SUPPORTED:
        raise ValueError(f"code page {number} is not supported; supported: {', '.join(map(str, SUPPORTED))}")
    return number


class CodePage:
    """One Windows code page. Use :func:`get`."""

    def __init__(self, number: int, data: bytes):
        """Reads a table (decompressed). Raises ValueError when it is damaged."""
        try:
            self._read(number, data)
        except struct.error as e:
            raise ValueError(f"code page table {number} is damaged: {e}") from None

    def _read(self, number: int, data: bytes) -> None:
        if data[:6] != b"SHXCP1":
            raise ValueError(f"code page table {number}: bad header")
        found, kind = struct.unpack_from("<HB", data, 6)
        if found != number:
            raise ValueError(f"code page table {number}: holds code page {found}")
        self.number = number
        self.double_byte = kind == 2
        pos = 10
        self._single: Tuple[int, ...] = struct.unpack_from("<256H", data, pos)
        pos += 512
        self._pairs: Dict[int, Tuple[int, ...]] = {}
        for lead in range(256):
            if self._single[lead] == _LEAD:
                self._pairs[lead] = struct.unpack_from("<256H", data, pos)
                pos += 512
        (count,) = struct.unpack_from("<I", data, pos)
        pos += 4
        if pos + 4 * count != len(data):
            raise ValueError(f"code page table {number} is damaged: {len(data)} bytes, {pos + 4 * count} expected")
        encode: Dict[int, bytes] = {}
        for lead in sorted(self._pairs, reverse=True):  # so the first sequence in byte order wins
            for trail in range(255, -1, -1):
                c = self._pairs[lead][trail]
                if c != _NONE:
                    encode[c] = bytes([lead, trail])
        for b in range(255, -1, -1):
            c = self._single[b]
            if c not in (_NONE, _LEAD):
                encode[c] = bytes([b])
        for k in range(count):
            c, value = struct.unpack_from("<HH", data, pos + 4 * k)
            if value == _NONE:
                encode.pop(c, None)
            else:
                encode[c] = bytes([value]) if value < 0x100 else bytes([value >> 8, value & 0xFF])
        self._encode = encode

    def encode(self, ch: str) -> bytes:
        """The bytes of one character, or b"" when the code page has no exact equivalent."""
        return self._encode.get(ord(ch), b"") if len(ch) == 1 else b""

    def decode(self, data: bytes) -> str:
        """Text from bytes; a byte or byte pair that is no character becomes U+FFFD."""
        out = []
        i, n = 0, len(data)
        while i < n:
            c = self._single[data[i]]
            row = self._pairs.get(data[i])
            if c == _LEAD and row is not None and i + 1 < n and row[data[i + 1]] != _NONE:
                out.append(chr(row[data[i + 1]]))
                i += 2
                continue
            out.append(chr(0xFFFD) if c in (_NONE, _LEAD) else chr(c))
            i += 1
        return "".join(out)

    def is_lead_byte(self, b: int) -> bool:
        """Whether the byte starts a two-byte character."""
        return self._single[b] == _LEAD

    def decode_pair(self, lead: int, trail: int) -> Optional[str]:
        """The one character two bytes stand for, or None when they are not one character."""
        row = self._pairs.get(lead)
        c = _NONE if row is None else row[trail]
        return None if c == _NONE else chr(c)

    def __repr__(self) -> str:
        return f"CodePage({self.number})"


def get(value: Union[int, str]) -> CodePage:
    """The code page with this number or name (see :func:`code_page_number`). Raises ValueError for another
    code page, or when its table is missing or damaged."""
    number = code_page_number(value)
    page = _cache.get(number)
    if page is None:
        with _lock:
            page = _cache.get(number)
            if page is None:
                try:
                    data = zlib.decompress((_FOLDER / f"cp{number}.bin").read_bytes(), -15)
                except (OSError, zlib.error) as e:
                    raise ValueError(f"code page table {number} is missing or damaged: {e}") from None
                page = _cache[number] = CodePage(number, data)
    return page
