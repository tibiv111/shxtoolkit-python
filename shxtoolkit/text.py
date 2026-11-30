# Copyright (c) 2026 Tibor Váncza
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was
# not distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""Text under AutoCAD's rules.

    style = TextStyle(font, height=2.5, width_factor=0.8)
    m = measure_text(style, "ABC")
    m.extents()        # AutoCAD's box (DBText.GeometricExtents), insertion point at the origin
    m.ink_box()        # tight box of what is drawn
    m.line_box()       # 0 .. advance by -below .. above (the font's line cell)
    m.lines()          # the drawn text as polylines

Placement: each glyph is scaled by text height / the font's reference height (its "above" value) and
starts where the previous glyph left the pen, in x and y. A character the font lacks is drawn with the
font's "?". The width factor scales x, the oblique angle shears by tan, backward mirrors x at the
insertion point, upside down mirrors y at the baseline; rotation and position place the result.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, replace
from typing import List, Optional, Sequence, Tuple

from . import codepage
from .font import UNIFONT, ShxFont
from .glyph import XY, Affine, GlyphOutline, extent_points, glyph_outline, ink_points, polylines, reference_height
from .interpreter import Box, bounding_box

QUESTION = 0x3F
HORIZONTAL = ("left", "center", "right", "aligned", "middle", "fit")  # DBText horizontal modes
VERTICAL = ("baseline", "bottom", "middle", "top")                    # DBText vertical modes
SYMBOLS = {"d": "°", "p": "±", "c": "∅"}            # %%d degree, %%p plus/minus, %%c diameter
# Shapes fonts: degree, plus/minus and diameter take the first of these codes the font has: 256-258; in
# version-1.0 fonts then the DOS code page 437 codes (diameter: phi) and 127-129.
SHAPES_SYMBOL_CODES = {0xB0: (256, 0xF8, 127), 0xB1: (257, 0xF1, 128), 0x2205: (258, 0xED, 129)}
# A character a shapes font lacks in the drawing's code page is looked up in these Windows code pages too.
ANSI_CODE_PAGES = (1250, 1251, 1252, 1253, 1254, 1255, 1256, 1257, 1258, 874)
# The lines %%u (underline), %%o (overline) and %%k (strike-through) draw: their height above the baseline, and
# how far left of the pen positions they run, in text heights.
LINE_HEIGHTS = {"u": -0.2, "o": 1.2, "k": 0.5}
LINE_SHIFT = 0.15
# \M+n code pages: Japanese, Traditional Chinese, Korean (Wansung), Korean (Johab), Simplified Chinese.
M_CODE_PAGES = {1: 932, 2: 950, 3: 949, 4: 1361, 5: 936}


def _drawing_bytes(ch: str, style: "TextStyle") -> bytes:
    """The character's bytes in the drawing's code page. A C1 control character (U+0080-U+009F) stands for the
    byte of the same value, even where the code page has another character there."""
    return bytes([ord(ch)]) if "\x80" <= ch <= "\x9f" else codepage.get(style.code_page).encode(ch)


@dataclass(frozen=True)
class TextStyle:
    font: ShxFont                       # main font (shapes or unifont)
    big_font: Optional[ShxFont] = None  # big font for double-byte characters
    height: float = 1.0
    width_factor: float = 1.0
    oblique_degrees: float = 0.0
    backward: bool = False
    upside_down: bool = False
    # The Windows code page AutoCAD runs with (SYSCODEPAGE; DWGCODEPAGE shows the same): a number, or a name
    # such as "cp932" or "ANSI_932", stored as the number. Supported: codepage.SUPPORTED.
    code_page: int = 1252

    def __post_init__(self) -> None:
        object.__setattr__(self, "code_page", codepage.code_page_number(self.code_page))


# ---------------------------------------------------------------------- characters to glyph codes
def _is_hex(s: str) -> bool:
    return len(s) == 4 and all(c in "0123456789abcdefABCDEF" for c in s)


def _is_digits(s: str, n: int) -> bool:
    """Exactly n ASCII digits (str.isdigit would also accept superscripts and other scripts' digits)."""
    return len(s) == n and all("0" <= c <= "9" for c in s)


class _Unconverted(int):
    """The "?" drawn for a character the style has no code for. It equals QUESTION and remembers the character,
    so that measuring lists it in `missing`."""

    def __new__(cls, character: int) -> "_Unconverted":
        value = super().__new__(cls, QUESTION)
        value.character = character
        return value


def _for_char(ch: str, style: TextStyle) -> Tuple[ShxFont, int]:
    main, big = style.font, style.big_font
    if big is not None:
        raw = _drawing_bytes(ch, style)
        if len(raw) == 2 and any(lo <= raw[0] <= hi for lo, hi in big.ranges):
            return big, (raw[1] << 8) | raw[0]  # the big font's internal (byte-swapped) code
        # A unifont style takes a character below 0x80 from the big font when the big font has it
        # (measured: the space of bigfont, extfont and whgdtxt).
        if main.kind == UNIFONT and len(raw) == 1 and raw[0] < 0x80 and big.lookup(raw[0]) is not None:
            return big, raw[0]
    cp = ord(ch)
    if main.kind == UNIFONT:
        return main, cp if cp <= 0xFFFF else _Unconverted(cp)
    if cp in SHAPES_SYMBOL_CODES:
        codes = SHAPES_SYMBOL_CODES[cp]
        for code in codes if main.version == "1.0" else codes[:1]:
            if main.lookup(code) is not None:
                return main, code
    raw = _drawing_bytes(ch, style)
    if len(raw) == 1:
        if main.lookup(raw[0]) is not None:
            return main, raw[0]
        # a code the shapes font lacks comes from the big font when that has it and the code is a
        # single-byte code of a double-byte code page (below 0x80, or 0xA1-0xDF)
        if big is not None and (raw[0] < 0x80 or 0xA1 <= raw[0] <= 0xDF) and big.lookup(raw[0]) is not None:
            return big, raw[0]
    # then the other Windows code pages: the first code the shapes font has
    for page in ANSI_CODE_PAGES:
        if page == style.code_page:
            continue
        other = codepage.get(page).encode(ch)
        if len(other) == 1 and main.lookup(other[0]) is not None:
            return main, other[0]
    return main, raw[0] if len(raw) == 1 else _Unconverted(cp)  # missing: drawn as "?"


def _for_mbcs(n: int, value: int, style: TextStyle) -> Tuple[ShxFont, int]:
    """\\M+nXXXX: when the two bytes are one character in code page n, the text holds that character
    (then encoded in the drawing's code page); a user-defined (private-use) character is drawn as "?".
    Otherwise the raw code goes to the big font."""
    lead, trail = value >> 8, value & 0xFF
    ch = codepage.get(M_CODE_PAGES.get(n, style.code_page)).decode_pair(lead, trail)
    if ch is not None:
        if "\ue000" <= ch <= "\uf8ff":
            return style.font, _Unconverted(ord(ch))
        return _for_char(ch, style)
    if style.big_font is not None:
        return style.big_font, (trail << 8) | lead
    return style.font, _Unconverted(value)


def encode_text(text: str, style: TextStyle) -> List[Tuple[ShxFont, int]]:
    """(font, glyph code) for every character AutoCAD draws, in order.
    Handles %%d %%p %%c %%% %%nnn, \\U+xxxx and \\M+nxxxx. %%u, %%o and %%k (underline, overline,
    strike-through) switch a line on and off; measure_text draws them, measure_codes does not. A character
    the style has no code for is "?" here."""
    return _encode(text, style)[0]


def _encode(text: str, style: TextStyle) -> Tuple[List[Tuple[ShxFont, int]], List[Tuple[str, int, int]]]:
    """The glyph codes, and the lines: (kind, first code, end code) with kind "u", "o" or "k". A line runs over
    the codes from first to end (exclusive); one the text does not switch off runs to its end."""
    out: List[Tuple[ShxFont, int]] = []
    lines: List[Tuple[str, int, int]] = []
    started: dict = {}
    i, n = 0, len(text)
    while i < n:
        if text.startswith("%%", i) and i + 2 < n:
            c = text[i + 2].lower()
            if c in SYMBOLS:
                out.append(_for_char(SYMBOLS[c], style))
                i += 3
                continue
            if c == "%":
                out.append(_for_char("%", style))
                i += 3
                continue
            if c in "uok":
                if c in started:
                    lines.append((c, started.pop(c), len(out)))
                else:
                    started[c] = len(out)
                i += 3
                continue
            digits = text[i + 2:i + 5]
            if _is_digits(digits, 3):
                out.append((style.font, int(digits)))
                i += 5
                continue
        if text[i] == "\\" and text[i + 1:i + 3].upper() == "U+" and _is_hex(text[i + 3:i + 7]):
            out.append(_for_char(chr(int(text[i + 3:i + 7], 16)), style))
            i += 7
            continue
        if text[i] == "\\" and text[i + 1:i + 3].upper() == "M+" and _is_digits(text[i + 3:i + 4], 1) \
                and _is_hex(text[i + 4:i + 8]):
            out.append(_for_mbcs(int(text[i + 3]), int(text[i + 4:i + 8], 16), style))
            i += 8
            continue
        out.append(_for_char(text[i], style))
        i += 1
    lines += [(kind, started[kind], len(out)) for kind in "uok" if kind in started]  # lines left on run to the end
    return out, lines


# ---------------------------------------------------------------------- measuring
@dataclass(frozen=True)
class PlacedGlyph:
    font: ShxFont
    code: int
    outline: GlyphOutline
    origin: XY       # pen position where the glyph starts (drawing units, before width factor and slant)
    scale: float     # drawing units per font unit


@dataclass(frozen=True)
class TextMeasure:
    style: TextStyle
    glyphs: Tuple[PlacedGlyph, ...]
    end: XY                      # pen position after the text (drawing units, before width factor)
    # (font, code) the font lacks: drawn as "?" (dropped if no "?"). A character the style has no code for (not in
    # the code page, beyond U+FFFF in a unifont, a user-defined character) is listed with the main font and its
    # Unicode code point; a \M+ code that is no character, in a style without a big font, with its four hex digits.
    missing: Tuple[Tuple[ShxFont, int], ...]
    # the lines of %%u, %%o and %%k: (kind, points), each a polyline through the pen positions of the
    # characters it runs over (drawing units, before width factor and slant)
    decorations: Tuple[Tuple[str, Tuple[XY, ...]], ...] = ()

    @property
    def advance(self) -> float:
        """Distance from the insertion point to where the next character would start (width factor applied)."""
        return self.end[0] * self.style.width_factor

    def extents(self, rotation_degrees: float = 0.0, position: XY = (0.0, 0.0)) -> Optional[Box]:
        """AutoCAD's box of the text (DBText.GeometricExtents): the box of the unslanted text, its four
        corners slanted, mirrored and rotated, then boxed again. Looser than the ink when slanted or rotated."""
        return self._corner_box(self.text_box(), rotation_degrees, position)

    def text_box(self) -> Optional[Box]:
        """The box of the unslanted text in drawing units, width factor applied, before slant, mirroring and
        rotation: the box extents() starts from. None when nothing is drawn. With a line (%%u, %%o, %%k) it
        holds the line, and a glyph of a unifont that draws nothing (such as a space) counts with its cell."""
        w = self.style.width_factor
        points = []
        for g in self.glyphs:
            ext = extent_points(g.outline)
            if not ext and self.decorations and g.font.kind == UNIFONT:
                ext = [(0.0, 0.0), g.outline.end]
            points += [(w * (g.origin[0] + g.scale * x), g.origin[1] + g.scale * y) for x, y in ext]
        points += [(w * x, y) for _, line in self.decorations for x, y in line]
        return bounding_box(points)

    def ink_box(self, rotation_degrees: float = 0.0, position: XY = (0.0, 0.0)) -> Optional[Box]:
        """Tight box of the drawn lines and arcs after every transformation (dots are not ink)."""
        points: List[XY] = []
        for g in self.glyphs:
            points += ink_points(g.outline.segments, self._glyph_map(g, rotation_degrees, position))
        points += [p for line in self._decoration_lines(rotation_degrees, position) for p in line]
        return bounding_box(points)

    def line_box(self, rotation_degrees: float = 0.0, position: XY = (0.0, 0.0)) -> Box:
        """The line cell: 0 .. advance, from the main font's -below to +above (= height), transformed
        like extents()."""
        info = self.style.font.info
        s = self.style.height / reference_height(self.style.font)
        box = Box(min(0.0, self.advance), -info.below * s, max(0.0, self.advance), info.above * s)
        return self._corner_box(box, rotation_degrees, position)

    def lines(self, rotation_degrees: float = 0.0, position: XY = (0.0, 0.0),
              max_angle_degrees: float = 5.0) -> List[List[XY]]:
        """The drawn text as polylines in drawing units; arcs become chords of at most max_angle_degrees."""
        out: List[List[XY]] = []
        for g in self.glyphs:
            out += polylines(g.outline.segments, self._glyph_map(g, rotation_degrees, position), max_angle_degrees)
        return out + self._decoration_lines(rotation_degrees, position)

    def _decoration_lines(self, rotation_degrees: float, position: XY) -> List[List[XY]]:
        """The lines that are drawn: a line over no character is a point, which counts in AutoCAD's box only."""
        a, b, c, d = self._linear(rotation_degrees, self.style.width_factor)
        return [[(a * x + b * y + position[0], c * x + d * y + position[1]) for x, y in line]
                for _, line in self.decorations if len(line) > 1]

    # ------------------------------------------------------------------ justification
    def justification_box(self) -> Optional[Box]:
        """The box AutoCAD justifies the text by, in drawing units before slant, mirroring and rotation:
        the extent points of the glyphs that draw something, the pen positions where glyphs that draw
        nothing (such as spaces) start and end, and the points of the %%u, %%o and %%k lines. None for an
        empty text."""
        w = self.style.width_factor
        xs: List[float] = []
        ys: List[float] = []
        for g in self.glyphs:
            points = extent_points(g.outline)
            if not points:  # the whole cell: from where the pen starts to where it ends
                points = [(0.0, 0.0), g.outline.end]
            xs += [w * (g.origin[0] + g.scale * x) for x, _ in points]
            ys += [g.origin[1] + g.scale * y for _, y in points]
        for _, line in self.decorations:
            xs += [w * x for x, _ in line]
            ys += [y for _, y in line]
        if not xs:
            return None
        return Box(min(xs), min(ys), max(xs), max(ys))

    def alignment_offset(self, horizontal: str = "left", vertical: str = "baseline") -> XY:
        """Where AutoCAD puts the alignment point relative to the insertion point, in drawing units before
        rotation. horizontal: left, center, right, middle (vertical is then ignored), aligned, fit
        (both: the insertion point is the first point, so the offset is 0); vertical: baseline, bottom,
        middle, top. Mirroring reverses the offset."""
        if horizontal not in HORIZONTAL or vertical not in VERTICAL:
            raise ValueError(f"unknown justification {horizontal!r}/{vertical!r}")
        st = self.style
        box = self.justification_box() or Box(0.0, 0.0, 0.0, 0.0)
        if horizontal in ("center", "middle"):
            dx = (box.min_x + box.max_x) / 2
        elif horizontal == "right":
            dx = box.max_x
        else:
            dx = 0.0
        if horizontal == "middle":
            dy = (box.min_y + box.max_y) / 2
        elif horizontal in ("aligned", "fit") or vertical == "baseline":
            dy = 0.0
        elif vertical == "bottom":  # the descent of the big font when the style has one
            descent_font = st.big_font if st.big_font is not None else st.font
            dy = -descent_font.info.below * st.height / reference_height(descent_font)
        elif vertical == "middle":
            dy = st.height / 2
        else:
            dy = st.height
        return (-dx if st.backward else dx), (-dy if st.upside_down else dy)

    def insertion_point(self, alignment_point: XY, horizontal: str = "left", vertical: str = "baseline",
                        rotation_degrees: float = 0.0) -> XY:
        """The insertion point (DBText.Position) AutoCAD gives a text justified at alignment_point.
        For aligned and fit text it is the first point; use fit_text for their size."""
        dx, dy = self.alignment_offset(horizontal, vertical)
        cr, sr = math.cos(math.radians(rotation_degrees)), math.sin(math.radians(rotation_degrees))
        return alignment_point[0] - (cr * dx - sr * dy), alignment_point[1] - (sr * dx + cr * dy)

    # ------------------------------------------------------------------ transformations
    def _linear(self, rotation_degrees: float, width: float) -> Tuple[float, float, float, float]:
        """2x2 map of text-space (x, y) after the width factor `width`: slant, mirror, rotate."""
        st = self.style
        k = math.tan(math.radians(st.oblique_degrees))
        mx = -1.0 if st.backward else 1.0
        my = -1.0 if st.upside_down else 1.0
        cr, sr = math.cos(math.radians(rotation_degrees)), math.sin(math.radians(rotation_degrees))
        # [[mx, 0], [0, my]] . [[width, k], [0, 1]] = [[mx*width, mx*k], [0, my]], then the rotation
        a, b, c, d = mx * width, mx * k, 0.0, my
        return cr * a - sr * c, cr * b - sr * d, sr * a + cr * c, sr * b + cr * d

    def _glyph_map(self, g: PlacedGlyph, rotation_degrees: float, position: XY) -> Affine:
        a, b, c, d = self._linear(rotation_degrees, self.style.width_factor)
        ox, oy = g.origin
        return Affine(a * g.scale, b * g.scale, c * g.scale, d * g.scale,
                      a * ox + b * oy + position[0], c * ox + d * oy + position[1])

    def _corner_box(self, box: Optional[Box], rotation_degrees: float, position: XY) -> Optional[Box]:
        if box is None:
            return None
        a, b, c, d = self._linear(rotation_degrees, 1.0)  # box is already in width-factor space
        corners = [(box.min_x, box.min_y), (box.max_x, box.min_y), (box.max_x, box.max_y), (box.min_x, box.max_y)]
        return bounding_box((a * x + b * y + position[0], c * x + d * y + position[1]) for x, y in corners)


def measure_text(style: TextStyle, text: str) -> TextMeasure:
    """Place a string with AutoCAD's rules, with the lines of %%u, %%o and %%k."""
    codes, lines = _encode(text, style)
    return _measure(style, codes, lines)


def fit_text(style: TextStyle, text: str, first: XY, second: XY, horizontal: str = "fit") -> Tuple[TextStyle, float]:
    """Aligned and fit text: the style AutoCAD gives a text that runs from first to second, and its
    rotation in degrees, in [0, 360). "aligned" scales the height (the width factor stays), "fit" the width
    factor (the height stays); the text starts at first. Backward text runs the other way, so its rotation is
    turned by 180 degrees. The scale is the distance over the right edge of the justification box; when that
    edge lies left of the start (a text that is only a line), over its distance from the start. The style is
    unchanged when the edge is at the start."""
    if horizontal not in ("aligned", "fit"):
        raise ValueError(f"fit_text needs 'aligned' or 'fit', not {horizontal!r}")
    dx, dy = second[0] - first[0], second[1] - first[1]
    distance = math.sqrt(dx * dx + dy * dy)
    rotation = (math.degrees(math.atan2(dy, dx)) + (180.0 if style.backward else 0.0)) % 360.0
    unit = replace(style, height=1.0) if horizontal == "aligned" else replace(style, width_factor=1.0)
    box = measure_text(unit, text).justification_box()
    if box is None or box.max_x == 0:
        return style, rotation
    if horizontal == "aligned":
        return replace(style, height=distance / abs(box.max_x)), rotation
    return replace(style, width_factor=distance / abs(box.max_x)), rotation


def measure_codes(style: TextStyle, codes: Sequence[Tuple[ShxFont, int]]) -> TextMeasure:
    """Place glyphs given as (font, code), e.g. from encode_text. A code its font lacks is drawn with the
    main font's "?" (or dropped when there is none) and listed in `missing`. The lines of %%u, %%o and %%k are
    not drawn: measure_text the text for them."""
    return _measure(style, codes, ())


def _measure(style: TextStyle, codes: Sequence[Tuple[ShxFont, int]],
             lines: Sequence[Tuple[str, int, int]]) -> TextMeasure:
    placed: List[PlacedGlyph] = []
    missing: List[Tuple[ShxFont, int]] = []
    pens: List[XY] = []  # the pen position before each code, then after the last
    x = y = 0.0
    for font, code in codes:
        pens.append((x, y))
        if isinstance(code, _Unconverted):  # a character without a code: drawn as "?", listed by its own code
            missing.append((style.font, code.character))
        outline = glyph_outline(font, code, style.font)
        if outline is None:
            if not isinstance(code, _Unconverted):  # listed above
                missing.append((font, code))
            font = style.font
            outline = glyph_outline(font, QUESTION)
            if outline is None:
                continue
        s = style.height / reference_height(font)
        placed.append(PlacedGlyph(font, outline.code, outline, (x, y), s))
        x += s * outline.end[0]
        y += s * outline.end[1]
    pens.append((x, y))
    # A line runs through the pen positions of its characters, shifted left, at its height above the pen; a
    # line over no character is a point.
    h = style.height
    decorations = tuple((kind, tuple((px - LINE_SHIFT * h, py + LINE_HEIGHTS[kind] * h) for px, py in pens[first:end + 1]))
                        for kind, first, end in lines)
    return TextMeasure(style, tuple(placed), (x, y), tuple(missing), decorations)
