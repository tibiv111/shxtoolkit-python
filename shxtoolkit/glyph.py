# Copyright (c) 2026 Tibor Váncza
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was
# not distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""Glyphs under AutoCAD's rules.

A GlyphOutline holds what a glyph draws, in font units: lines and arcs in drawing order, the dots where
the pen is put down, and the pen position at the end (where the next glyph starts).

Two boxes:
- extents(): AutoCAD's box. Line end points and dots count; an arc counts with its chord-sagitta
  rectangle (up to 180 degrees) or its full circle's box (more than 180 degrees). This is what
  AutoCAD reports, not the tight ink.
- ink_box(): the tight box of the drawn lines and arcs (exact arc extremes; dots are not ink).
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Iterable, List, NamedTuple, Optional, Sequence, Tuple

from .font import BIGFONT, Glyph, ShxFont
from .interpreter import AUTOCAD, PI, Arc, Box, Dot, Line, Segment, arc_sweep, bounding_box, interpret

XY = Tuple[float, float]


class Affine(NamedTuple):
    """x' = a*x + b*y + e,  y' = c*x + d*y + f"""
    a: float = 1.0
    b: float = 0.0
    c: float = 0.0
    d: float = 1.0
    e: float = 0.0
    f: float = 0.0

    def apply(self, x: float, y: float) -> XY:
        return self.a * x + self.b * y + self.e, self.c * x + self.d * y + self.f


IDENTITY = Affine()


@dataclass(frozen=True)
class GlyphOutline:
    code: int
    segments: Tuple[Segment, ...]   # drawn lines and arcs, in drawing order
    dots: Tuple[Dot, ...]           # points where the pen was put down
    end: XY                         # pen position after the glyph: the next glyph starts there
    problems: Tuple[str, ...] = ()

    @property
    def advance(self) -> float:
        return self.end[0]

    def extents(self) -> Optional[Box]:
        """AutoCAD's box of this glyph in font units, or None when it draws nothing."""
        return bounding_box(extent_points(self))

    def ink_box(self) -> Optional[Box]:
        """Tight box of the drawn lines and arcs in font units, or None when nothing is drawn."""
        return bounding_box(ink_points(self.segments, IDENTITY))

    def polylines(self, max_angle_degrees: float = 5.0) -> List[List[XY]]:
        """The drawn lines as polylines in font units; arcs become chords of at most max_angle_degrees."""
        return polylines(self.segments, IDENTITY, max_angle_degrees)


def reference_height(font: ShxFont) -> float:
    """Font units that make up one unit of text height: the "above" value (text fonts, big fonts);
    the height field of an extended big font; 8 for a big font whose record starts with 0
    (gbcbig: as AutoCAD 2026 scales it; the reason is unknown)."""
    info = font.info
    if info.above > 0:
        return float(info.above)
    if info.extended and info.height_ref > 0:
        return info.height_ref
    if font.kind == BIGFONT and info.present:
        return 8.0
    return 1.0  # no font information: not measured in AutoCAD


def outline(font: ShxFont, glyph: Glyph, main_font: Optional[ShxFont] = None) -> GlyphOutline:
    """Interpret one glyph with AutoCAD's rules. For a big font, pass the style's main font: subshapes
    the big font lacks are taken from it, at the main font's size."""
    scale = reference_height(font) / reference_height(main_font) if main_font is not None else 1.0
    it = interpret(font, glyph, AUTOCAD, main_font, scale)
    return GlyphOutline(glyph.code, tuple(it.segments), tuple(it.dots), (it.x, it.y), tuple(it.problems))


def glyph_outline(font: ShxFont, code: int, main_font: Optional[ShxFont] = None) -> Optional[GlyphOutline]:
    """The glyph for a code (first matching entry wins), or None if the font has none."""
    glyph = font.lookup(code)
    return outline(font, glyph, main_font) if glyph is not None else None


# ---------------------------------------------------------------------- geometry helpers
def arc_point(arc: Arc, angle: float) -> XY:
    return arc.cx + arc.r * math.cos(angle), arc.cy + arc.r * math.sin(angle)


def _within(arc: Arc, angle: float) -> bool:
    start, sweep = arc_sweep(arc)
    return (angle - start) % (2 * PI) <= sweep + 1e-12


def arc_bounding_points(arc: Arc) -> List[XY]:
    """The points AutoCAD's box uses for an arc: the ends of its chord and of the chord moved out by
    the sagitta (up to 180 degrees), or the corners of its circle's box (more than 180 degrees)."""
    start, sweep = arc_sweep(arc)
    if sweep > PI + 1e-9:
        return [(arc.cx - arc.r, arc.cy - arc.r), (arc.cx + arc.r, arc.cy + arc.r)]
    mid = start + sweep / 2
    h = arc.r * (1 - math.cos(sweep / 2))  # sagitta
    sx, sy = h * math.cos(mid), h * math.sin(mid)
    points = []
    for angle in (start, start + sweep):
        px, py = arc_point(arc, angle)
        points += [(px, py), (px + sx, py + sy)]
    return points


def boxed_segments(segments: Sequence[Segment]) -> List[Segment]:
    """The segments as AutoCAD boxes them: an arc that turns back along the previous arc (same circle, the
    other direction, starting where that one ends) is joined to it, and the joined arc's sweep is the sum of
    both sweeps (two half circles make a full circle). A joined arc is not joined again."""
    out: List[Segment] = []
    joinable = False  # the last segment is an arc of the glyph, not a joined pair
    for s in segments:
        prev = out[-1] if out else None
        if (joinable and isinstance(s, Arc) and isinstance(prev, Arc) and prev.clockwise != s.clockwise
                and abs(prev.cx - s.cx) < 1e-9 and abs(prev.cy - s.cy) < 1e-9 and abs(prev.r - s.r) < 1e-9
                and abs(math.remainder(prev.end - s.start, 2 * PI)) < 1e-9):
            total = min(arc_sweep(prev)[1] + arc_sweep(s)[1], 2 * PI)
            end = prev.start - total if prev.clockwise else prev.start + total
            out[-1] = Arc(prev.cx, prev.cy, prev.r, prev.start, end, prev.clockwise)
            joinable = False
        else:
            out.append(s)
            joinable = True
    return out


def extent_points(glyph: GlyphOutline) -> List[XY]:
    """Every point AutoCAD's box of the glyph is made of, in font units."""
    points: List[XY] = [(d.x, d.y) for d in glyph.dots]
    for s in boxed_segments(glyph.segments):
        if isinstance(s, Line):
            points += [(s.x0, s.y0), (s.x1, s.y1)]
        else:
            points += arc_bounding_points(s)
    return points


def ink_points(segments: Iterable[Segment], m: Affine) -> List[XY]:
    """Points whose box is the exact box of the segments after the affine map m."""
    points: List[XY] = []
    for s in segments:
        if isinstance(s, Line):
            points += [m.apply(s.x0, s.y0), m.apply(s.x1, s.y1)]
            continue
        start, sweep = arc_sweep(s)
        angles = [start, start + sweep]
        # x'(t) = a*r*cos t + b*r*sin t + ...: extremes where tan t = b / a (same for y' with c, d)
        for t in (math.atan2(m.b, m.a), math.atan2(m.d, m.c)):
            for candidate in (t, t + PI):
                if _within(s, candidate):
                    angles.append(candidate)
        points += [m.apply(*arc_point(s, a)) for a in angles]
    return points


def polylines(segments: Sequence[Segment], m: Affine, max_angle_degrees: float = 5.0) -> List[List[XY]]:
    """Chain the segments into polylines (a new one wherever they do not connect), mapped by m."""
    step = math.radians(max(max_angle_degrees, 0.01))
    lines: List[List[XY]] = []
    current: List[XY] = []
    for s in segments:
        if isinstance(s, Line):
            pts = [(s.x0, s.y0), (s.x1, s.y1)]
        else:
            start, sweep = arc_sweep(s)
            n = max(1, math.ceil(sweep / step - 1e-9))
            ts = [start + sweep * k / n for k in range(n + 1)]
            if s.clockwise:
                ts.reverse()
            pts = [arc_point(s, t) for t in ts]
        if current and math.isclose(current[-1][0], pts[0][0], abs_tol=1e-9) \
                and math.isclose(current[-1][1], pts[0][1], abs_tol=1e-9):
            current += pts[1:]
        else:
            if len(current) > 1:
                lines.append(current)
            current = list(pts)
    if len(current) > 1:
        lines.append(current)
    return [[m.apply(x, y) for x, y in line] for line in lines]
