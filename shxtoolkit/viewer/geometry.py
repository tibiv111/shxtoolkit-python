# Copyright (c) 2026 Tibor Váncza
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was
# not distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""Glyph geometry with the same results as SHX Viewer 1.1.

Behaviour:
- every position change adds a point (x, y, pen); the glyph box only grows with pen-down points
- arcs are sampled every 5 degrees (2*pi/72) plus the exact end point
- code 14 always skips the next command; subshapes share the caller's state
- the font box is the union of the boxes of all glyphs that drew something

The floating-point operations use ordinary double arithmetic in a fixed order; only sin/cos/atan
results may differ from the viewer's in the last bit.
Malformed data never raises: it is recorded in GlyphGeometry.problems.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable, List, Optional

from ..font import Glyph, ShxFont
from ..interpreter import EMPTY, VIEWER, Box, Point, interpret


@dataclass
class GlyphGeometry:
    """The points and box of one glyph, as the viewer computes them."""

    code: int
    points: List[Point]
    ink: bool          # True if at least one pen-down point was added
    raw_box: Box       # the viewer's box values (EMPTY sentinels when nothing was drawn)
    problems: List[str] = field(default_factory=list)

    @property
    def box(self) -> Optional[Box]:
        """The viewer's glyph box, or None when the glyph drew nothing."""
        return self.raw_box if self.ink else None

    @property
    def advance(self) -> float:
        """The pen's final X: what the Text Sample View advances by."""
        return self.points[-1].x - self.points[0].x


def build_glyph(font: ShxFont, glyph: Glyph) -> GlyphGeometry:
    """Interpret one glyph's specification bytes with the viewer's rules."""
    it = interpret(font, glyph, VIEWER)
    raw = Box(it.min_x, it.min_y, it.max_x, it.max_y)
    return GlyphGeometry(glyph.code, it.points, it.ink, raw, it.problems)


def glyph_geometry(font: ShxFont, code: int) -> Optional[GlyphGeometry]:
    """Look up a glyph by code (viewer lookup rules) and build it; None if it does not exist."""
    glyph = font.lookup(code)
    return build_glyph(font, glyph) if glyph is not None else None


def font_box(font: ShxFont, geometries: Optional[Iterable[GlyphGeometry]] = None) -> Optional[Box]:
    """Union of the boxes of all inked glyphs in list order.
    None when no glyph draws anything.
    Pass the already built geometries of font.glyphs(), in that order, to avoid rebuilding them."""
    if geometries is None:
        geometries = (build_glyph(font, glyph) for glyph in font.glyphs())
    min_x = min_y = EMPTY
    max_x = max_y = -EMPTY
    any_ink = False
    for g in geometries:
        if not g.ink:
            continue
        any_ink = True
        b = g.raw_box
        if b.min_x < min_x:
            min_x = b.min_x
        if b.max_x > max_x:
            max_x = b.max_x
        if b.min_y < min_y:
            min_y = b.min_y
        if b.max_y > max_y:
            max_y = b.max_y
    return Box(min_x, min_y, max_x, max_y) if any_ink else None
