# Copyright (c) 2026 Tibor Váncza
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was
# not distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""SHX Viewer's pixel output, for comparing with screenshots.

glyph_pixels() reproduces the icon view and the Detail View; text_pixels() reproduces the Text Sample
View. All divisions by 20 or 5 are integer divisions that truncate toward zero, and every pixel
coordinate is truncated toward zero.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import List, NamedTuple, Optional, Sequence, Tuple

from ..font import FontInfo
from ..interpreter import Box, truncate_int32
from .geometry import GlyphGeometry

ZOOM_MIN, ZOOM_MAX = 0.08, 10.0     # Detail View: PageDown only while zoom >= 0.08, PageUp only while <= 10
ICON_CELL = (2, 2, 46, 46)          # icon view cell inside the 48x48 icon (left, top, right, bottom)
DETAIL_INSET = (13, 26, 13, 15)     # Detail View cell = client rect inset by left, top, right, bottom
DETAIL_CLIENT = (0, 0, 440, 430)    # Detail View client rect: the window has a fixed 440x430 size


class PixelPoint(NamedTuple):
    x: int
    y: int
    pen: bool  # True: a line to this point; False: a move


@dataclass
class GlyphPixels:
    points: List[PixelPoint]                        # empty when the viewer draws nothing (< 2 points)
    scale: float                                    # pixels per shape unit
    origin: Tuple[int, int]                         # pixel of the glyph's (0, 0)
    cell_box: Optional[Tuple[int, int, int, int]]   # Detail View red box: left, bottom, width, height


@dataclass
class TextPixels:
    glyphs: List[List[PixelPoint]]
    scale: float
    baseline: int


def _cdiv(a: int, b: int) -> int:
    """Integer division that truncates toward zero."""
    q = abs(a) // abs(b)
    return q if (a >= 0) == (b > 0) else -q


def detail_cell(client: Tuple[int, int, int, int] = DETAIL_CLIENT) -> Tuple[int, int, int, int]:
    """The Detail View drawing cell for a dialog client rectangle (default: the viewer's fixed size).
    These are the viewer's own pixels; on a scaled display (e.g. 125%) Windows stretches them."""
    left, top, right, bottom = client
    l, t, r, b = DETAIL_INSET
    return left + l, top + t, right - r, bottom - b


def glyph_pixels(font_box: Box, geometry: GlyphGeometry, cell: Sequence[int], zoom: float = 1.0,
                 pan: Tuple[int, int] = (0, 0), info: Optional[FontInfo] = None) -> GlyphPixels:
    """Pixel points as the icon view (zoom 1, no pan, no info) or the Detail View draws them.
    Pass the font's info to also get the Detail View's red cell box."""
    left, top, right, bottom = cell
    width, height = right - left, bottom - top
    sx = width / (font_box.max_x - font_box.min_x) if font_box.max_x != font_box.min_x else math.inf
    sy = height / (font_box.max_y - font_box.min_y) if font_box.max_y != font_box.min_y else math.inf
    s = sy if sx > sy else sx  # the viewer keeps sx unless it is strictly larger
    scale = s * zoom * 0.9
    off_x = font_box.min_x * scale
    off_y = font_box.min_y * scale
    origin_x = left + _cdiv(width, 20) + pan[0]
    origin_y = bottom - _cdiv(height, 20) + pan[1]
    box = None
    if info is not None:
        box = (origin_x - truncate_int32(off_x), origin_y + truncate_int32(off_y),
               truncate_int32(info.width_ref * scale), truncate_int32(info.height_ref * scale))
    points: List[PixelPoint] = []
    if len(geometry.points) >= 2:
        for p in geometry.points:
            points.append(PixelPoint(truncate_int32(scale * p.x - off_x) + origin_x,
                                     origin_y - truncate_int32(scale * p.y - off_y), p.pen))
    origin = (origin_x - truncate_int32(off_x), origin_y + truncate_int32(off_y))
    return GlyphPixels(points, scale, origin, box)


def text_pixels(font_box: Box, glyphs: Sequence[GlyphGeometry], rect: Sequence[int], flags: int = 0,
                width_factor: float = 1.0, oblique: float = 0.0) -> TextPixels:
    """Pixel points as the Text Sample View draws a string.
    flags: 1 = backwards, 2 = upside down, 4 = vertical (not offered in the viewer's UI)."""
    left, top, right, bottom = rect
    width, height = right - left, bottom - top
    x0 = right - 2 if flags & 1 else left + 2
    baseline = top + (_cdiv(height, 5) if flags & 2 else _cdiv(height * 4, 5))
    total = 0.0
    for g in glyphs:
        total = total + (g.points[-1].x - g.points[0].x)
    font_height = font_box.max_y - font_box.min_y
    try:
        s_width = width / (total * width_factor)
    except ZeroDivisionError:
        s_width = math.inf
    try:
        s_height = height * 0.8 / font_height * 1.0
    except ZeroDivisionError:
        s_height = math.inf
    s = s_width if (s_width < s_height or math.isnan(s_width) or math.isnan(s_height)) else s_height
    step = s * width_factor
    lean = math.sin(math.pi * oblique * 0.005555555555555556)
    out: List[List[PixelPoint]] = []
    for g in glyphs:
        pts: List[PixelPoint] = []
        for p in g.points:
            a = s * p.y
            x = s * p.x * width_factor + a * lean
            y = a
            if flags & 1:
                x = -x
            if flags & 2:
                y = -y
            pts.append(PixelPoint(truncate_int32(x) + x0, baseline - truncate_int32(y), p.pen))
        out.append(pts)
        if flags & 4:
            baseline = baseline - truncate_int32(font_height) if flags & 2 else baseline + truncate_int32(font_height)
        else:
            advance = truncate_int32((g.points[-1].x - g.points[0].x) * step)
            x0 = x0 - advance if flags & 1 else x0 + advance
    return TextPixels(out, s, baseline)
