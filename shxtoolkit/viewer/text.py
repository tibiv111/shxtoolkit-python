# Copyright (c) 2026 Tibor Váncza
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was
# not distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""Text as SHX Viewer's Text Sample View handles it.

tokenize() turns the input into glyph codes with the viewer's rules (%%d/%%p/%%c, %%nnn, \\U+xxxx,
and big fonts' two-byte pairing). layout_text() places the glyphs one after another, the way the
viewer advances: each glyph moves the pen by its final X (not by its ink box).

In the viewer's terms a string's width is sum(advance) * width_factor and its height is the
font box height. The viewer has no text-height setting: it only fits the result into its window
(see pixels.py for that pixel layer). AutoCAD's rules are in shxtoolkit.text.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional, Union

from ..font import BIGFONT, UNIFONT, ShxFont
from ..interpreter import Box
from .geometry import GlyphGeometry, build_glyph, font_box

TextInput = Union[str, bytes]


def _to_bytes(text: TextInput, encoding: str) -> bytes:
    data = text.encode(encoding) if isinstance(text, str) else bytes(text)
    nul = data.find(b"\x00")
    return data if nul < 0 else data[:nul]  # the text ends at the first NUL byte


def _hex_digit(c: int) -> Optional[int]:
    if 0x30 <= c <= 0x39:
        return c - 0x30
    if 0x41 <= c <= 0x46:
        return c - 0x37
    if 0x61 <= c <= 0x66:
        return c - 0x57
    return None


def next_code(data: bytes, pos: int, kind: str):
    """Decode one character at data[pos:]. Returns (code, bytes consumed)."""
    rest = data[pos:]
    n = len(rest)
    b0 = rest[0]
    at = lambda i: rest[i] if i < n else 0  # bytes past the end read as 0

    if b0 == 0x25 and n > 2 and at(1) == 0x25:  # "%%"
        c = at(2)
        if c == 0x25:
            return 0x25, 3
        special = {0x43: (0x102, 0x2205), 0x63: (0x102, 0x2205),   # %%c diameter
                   0x44: (0x100, 0xB0), 0x64: (0x100, 0xB0),       # %%d degree
                   0x50: (0x101, 0xB1), 0x70: (0x101, 0xB1)}       # %%p plus/minus
        if c in special:
            shapes_or_big, uni = special[c]
            return (uni if kind == UNIFONT else shapes_or_big), 3
        if n > 4 and all(0x30 <= at(k) <= 0x39 for k in (2, 3, 4)):
            return int(rest[2:5].decode("ascii")) & 0xFFFF, 5
        return b0, 1  # malformed: a literal '%', never paired

    if b0 == 0x5C and at(1) in (0x55, 0x75) and at(2) == 0x2B and n > 6:  # "\U+xxxx"
        value = 0
        for k in range(3, 7):
            d = _hex_digit(at(k))
            if d is None:
                return b0, 1  # malformed: a literal '\', never paired
            value = value * 16 + d
        return value, 7

    if kind == BIGFONT and n > 1:  # big fonts: every byte with a successor starts a pair
        return b0 | (at(1) << 8), 2
    return b0, 1


def tokenize(text: TextInput, kind: str, encoding: str = "cp1252") -> List[int]:
    """All glyph codes for a string, in order (the viewer's rules)."""
    data = _to_bytes(text, encoding)
    codes, pos = [], 0
    while pos < len(data):
        code, used = next_code(data, pos, kind)
        codes.append(code)
        pos += used
    return codes


@dataclass
class PlacedGlyph:
    code: int
    x: float               # pen position where this glyph starts (shape units, width factor applied)
    geometry: GlyphGeometry


@dataclass
class TextLayout:
    glyphs: List[PlacedGlyph]
    width: float            # sum of advances * width factor (shape units)
    height: Optional[float]  # font box height (shape units); None if the font draws nothing
    missing: List[int] = field(default_factory=list)  # codes the font does not have (dropped)


def layout_text(font: ShxFont, text: TextInput, width_factor: float = 1.0,
                encoding: str = "cp1252", box: Optional[Box] = None) -> TextLayout:
    """Place the glyphs of a string the way the viewer advances them, in shape units.
    Pass a precomputed font box to avoid rebuilding every glyph of the font."""
    placed, missing, x = [], [], 0.0
    advance_sum = 0.0
    for code in tokenize(text, font.kind, encoding):
        glyph = font.lookup(code)
        if glyph is None:
            missing.append(code)
            continue
        geometry = build_glyph(font, glyph)
        placed.append(PlacedGlyph(code, x, geometry))
        advance_sum = advance_sum + geometry.advance
        x = advance_sum * width_factor
    fbox = box if box is not None else font_box(font)
    height = fbox.height if fbox is not None else None
    return TextLayout(placed, advance_sum * width_factor, height, missing)
