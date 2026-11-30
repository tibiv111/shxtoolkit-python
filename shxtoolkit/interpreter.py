# Copyright (c) 2026 Tibor Váncza
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was
# not distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""The SHX shape-command interpreter, shared by the AutoCAD rules and the viewer rules.

Two rule sets differ in a few details:
- VIEWER: SHX Viewer 1.1's results. A leading push starts with the pen up, an octant arc with a
  count of 0 is a full circle, fractional arcs use exact offsets, arcs follow the pen.
- AUTOCAD: AutoCAD 2026's results. A leading push keeps the pen down, a pen-down command marks a dot,
  a count of 0 draws nothing in shapes fonts, fractional offsets are whole degrees, arcs are drawn
  whatever the pen state.

The interpreter keeps two outputs:
- points / ink / min_x..max_y: the viewer's polyline (arcs sampled every 5 degrees) and its box,
  computed in double precision in a fixed order, with NaN-aware compares and truncation toward zero;
- segments / dots: the drawn lines and arcs as exact primitives, for the AutoCAD rules.
Malformed data never raises; problems are recorded.
"""
from __future__ import annotations

import math
import struct
from dataclasses import dataclass
from typing import List, NamedTuple, Optional, Union

from .font import BIGFONT, SHAPES, UNIFONT, Glyph, ShxFont

# Vector directions 0..15 (DX, DY).
DIRECTIONS = (
    (1.0, 0.0), (1.0, 0.5), (1.0, 1.0), (0.5, 1.0),
    (0.0, 1.0), (-0.5, 1.0), (-1.0, 1.0), (-1.0, 0.5),
    (-1.0, 0.0), (-1.0, -0.5), (-1.0, -1.0), (-0.5, -1.0),
    (0.0, -1.0), (0.5, -1.0), (1.0, -1.0), (1.0, -0.5),
)
PI = 3.141592653589793
TWO_PI = 6.283185307179586
QUARTER_PI = 0.7853981633974483
ARC_SEGMENTS = 72
ARC_STEP = TWO_PI / ARC_SEGMENTS
INV_256 = 0.00390625
BULGE_FACTOR = 0.003937007874015748  # 1/254
EMPTY = struct.unpack("<d", bytes.fromhex("824dc77261423347"))[0]  # "empty box" sentinel, about 1e35
MAX_STACK = 9        # deeper pushes are reported as a problem (the viewer holds 9 positions)
MAX_SUBSHAPE_DEPTH = 32
MAX_SUBSHAPE_CALLS = 4096  # per glyph: a damaged font whose glyphs call each other repeatedly is stopped


class Point(NamedTuple):
    x: float
    y: float
    pen: bool  # True: drawn from the previous point; False: a move


class Box(NamedTuple):
    min_x: float
    min_y: float
    max_x: float
    max_y: float

    @property
    def width(self) -> float:
        return self.max_x - self.min_x

    @property
    def height(self) -> float:
        return self.max_y - self.min_y


class Line(NamedTuple):
    """A drawn straight segment."""
    x0: float
    y0: float
    x1: float
    y1: float


class Arc(NamedTuple):
    """A drawn circular arc from angle start to angle end (radians), clockwise or not."""
    cx: float
    cy: float
    r: float
    start: float
    end: float
    clockwise: bool


class Dot(NamedTuple):
    """A point where the pen was put down (AutoCAD counts it in the extents)."""
    x: float
    y: float


Segment = Union[Line, Arc]


@dataclass(frozen=True)
class Rules:
    leading_push_lifts_pen: bool       # a glyph that starts with a push starts with the pen up
    zero_octants_circle_in_shapes: bool  # octant count 0 in a shapes font: full circle or nothing
    whole_degree_fractions: bool       # code 11 offsets rounded to whole degrees
    arcs_need_pen: bool                # arcs drawn only with the pen down
    pen_down_dots: bool                # code 1 marks a dot
    degenerate_arcs_ignored: bool      # a non-finite arc (zero-length bulge, infinite scale) leaves the pen alone
    exact_bulge_centres: bool          # bulge centres at any scale (else: an absolute tolerance, as the viewer)
    subshape_state_on_stack: bool      # an extended subshape keeps position and scale on the glyph's stack


VIEWER = Rules(leading_push_lifts_pen=True, zero_octants_circle_in_shapes=True,
               whole_degree_fractions=False, arcs_need_pen=True, pen_down_dots=False,
               degenerate_arcs_ignored=False, exact_bulge_centres=False, subshape_state_on_stack=True)
AUTOCAD = Rules(leading_push_lifts_pen=False, zero_octants_circle_in_shapes=False,
                whole_degree_fractions=True, arcs_need_pen=False, pen_down_dots=True,
                degenerate_arcs_ignored=True, exact_bulge_centres=True, subshape_state_on_stack=False)


# ---------------------------------------------------------------------- numeric helpers
def _div(a: float, b: float) -> float:
    """IEEE division (Python raises on division by zero)."""
    try:
        return a / b
    except ZeroDivisionError:
        if a == 0 or math.isnan(a):
            return math.nan
        return math.copysign(math.inf, a) * math.copysign(1.0, b)


def _sqrt(v: float) -> float:
    return math.sqrt(v) if v >= 0 else math.nan


def _cos(a: float) -> float:
    return math.cos(a) if math.isfinite(a) else math.nan


def _sin(a: float) -> float:
    return math.sin(a) if math.isfinite(a) else math.nan


def _asin(v: float) -> float:
    """asin computed as atan2(v, sqrt((1 - v)(1 + v))); NaN outside [-1, 1]."""
    if math.isnan(v) or abs(v) > 1.0:
        return math.nan
    return math.atan2(v, math.sqrt((1.0 - v) * (1.0 + v)))


def truncate_int32(v: float) -> int:
    """Float to int: truncate toward zero and keep the low 32 bits (signed).
    NaN, infinities and values beyond 64 bits give 0."""
    if not math.isfinite(v) or abs(v) >= 9.2e18:
        return 0
    t = int(v)
    return ((t + 0x80000000) & 0xFFFFFFFF) - 0x80000000


def _s8(b: int) -> int:
    return b - 256 if b > 127 else b


def arc_step_count(a0: float, a1: float, clockwise: bool) -> int:
    """Number of 5-degree steps for an arc. The arc gets n - 1 samples plus its end point."""
    if clockwise:
        start = a0 + TWO_PI if a0 < a1 else a0
        return truncate_int32((start - a1) / ARC_STEP) + 1
    start = a0 if (a0 <= a1 or math.isnan(a0) or math.isnan(a1)) else a0 - TWO_PI
    return truncate_int32((a1 - start) / ARC_STEP) + 1


def angle_of(cx: float, cy: float, px: float, py: float) -> float:
    """Angle of point P around centre C in [0, 2*pi)."""
    dy = py - cy
    dx = cx - px  # note the order: centre minus point
    r = _sqrt(dx * dx + dy * dy)
    v = _asin(_div(dy, r))
    if dy < 0 or math.isnan(dy):
        return v + TWO_PI if (dx < 0 or math.isnan(dx)) else PI - v
    return v if (dx <= 0 or math.isnan(dx)) else PI - v


def bulge_arc(dx: float, dy: float, bulge: float, exact: bool = False):
    """Centre, radius and angles of a bulge arc from (0,0) to (dx,dy).
    Returns (cx, cy, r, a0, a1, clockwise). exact: a half circle is recognised relative to the arc's size, so
    small arcs (after a scale-down) keep their centre; otherwise below an absolute tolerance, as the viewer."""
    d1 = dy * dy + dx * dx
    clockwise = bulge < 0.0
    c = _sqrt(d1)
    h = abs(bulge) * c * BULGE_FACTOR
    r = h * 0.5 + _div(c * c, h * 8.0)
    if dx == 0.0:
        cy = dy * 0.5
        t = _sqrt(max(r * r - cy * cy, 0.0) if exact else r * r - cy * cy)
        if clockwise:
            cx = -t if dy < 0.0 else t
        else:
            cx = -t if dy >= 0.0 else t
    else:
        q = _div(d1, dx + dx)
        m = _div(dy, dx)
        a = m * m + 1.0
        b = m * q * -2.0
        d = b * b - (q * q - r * r) * a * 4.0
        if (d <= 1e-9 * (b * b + abs((q * q - r * r) * a * 4.0))) if exact else d <= 0.001:
            root = 0.0
        else:
            s = math.sqrt(d)
            positive = clockwise if dx < 0.0 else not clockwise
            root = s if positive else -s
        cy = _div(root - b, a + a)
        cx = q - cy * m
    return cx, cy, r, angle_of(cx, cy, 0.0, 0.0), angle_of(cx, cy, dx, dy), clockwise


def arc_sweep(arc: Arc) -> tuple:
    """(start angle, positive sweep) of an arc, measured counter-clockwise."""
    a0, a1 = (arc.end, arc.start) if arc.clockwise else (arc.start, arc.end)
    raw = a1 - a0
    if raw >= TWO_PI - 1e-9:
        return a0, TWO_PI  # a full circle (the remainder alone could round to almost nothing)
    return a0, raw % TWO_PI


# ---------------------------------------------------------------------- interpreter
class Interpreter:
    """Runs one glyph's specification bytes under a rule set."""

    def __init__(self, font: ShxFont, code: int, rules: Rules = VIEWER, fallback: Optional[ShxFont] = None,
                 fallback_scale: float = 1.0):
        self.font = font
        self.code = code
        self.rules = rules
        # AutoCAD: subshapes a big font lacks come from the style's main font, drawn at that font's size
        self.fallback = fallback
        self.fallback_scale = fallback_scale
        # the kind of the text style's main font (the fallback when given): it decides octant arcs of count 0
        self.style_kind = fallback.kind if fallback is not None else font.kind
        self.x = self.y = 0.0
        self.sx = self.sy = 1.0
        self.pen = True
        self.skip = False
        self.stack: List[tuple] = []
        self.points: List[Point] = [Point(0.0, 0.0, False)]
        self.ink = False
        self.min_x = self.min_y = EMPTY
        self.max_x = self.max_y = -EMPTY
        self.segments: List[Segment] = []
        self.dots: List[Dot] = []
        self.problems: List[str] = []
        self._problem_set = set()
        self.depth = 0
        self.subshape_calls = 0
        self._pre_pop: Optional[tuple] = None  # where the pen was before a pop, until the pen moves again

    def problem(self, text: str) -> None:
        if text not in self._problem_set:
            self._problem_set.add(text)
            self.problems.append(text)

    def add(self, pen: bool) -> None:
        """Viewer output: add the current position as a point; the box only grows with pen-down points."""
        x, y = self.x, self.y
        self.points.append(Point(x, y, pen))
        if pen:
            self.ink = True
            if x < self.min_x:
                self.min_x = x
            if y < self.min_y:
                self.min_y = y
            if not (self.max_x >= x):  # also true for NaN, as the viewer's compare
                self.max_x = x
            if not (self.max_y >= y):
                self.max_y = y

    def move_to(self, x: float, y: float, pen: bool) -> None:
        """Go to (x, y) in a straight line, drawing it when the pen is down."""
        self._pre_pop = None
        if pen:
            self.segments.append(Line(self.x, self.y, x, y))
        self.x, self.y = x, y
        self.add(pen)

    def push(self, a: float, b: float) -> None:
        if len(self.stack) >= MAX_STACK:
            self.problem("position stack deeper than the viewer can hold")
        self.stack.append((a, b))

    def pop(self) -> tuple:
        if not self.stack:
            self.problem("pop on an empty position stack")
            return 0.0, 0.0
        return self.stack.pop()

    def arc(self, cx, cy, r, a0, a1, clockwise) -> None:
        finite = all(math.isfinite(v) for v in (cx, cy, r, a0, a1))
        if not finite and self.rules.degenerate_arcs_ignored:
            self.problem("degenerate arc ignored (zero length or infinite scale)")
            return
        if self.pen or not self.rules.arcs_need_pen:
            if finite:
                self.segments.append(Arc(cx, cy, r, a0, a1, clockwise))
        self._pre_pop = None
        step = -ARC_STEP if clockwise else ARC_STEP
        n = arc_step_count(a0, a1, clockwise)
        a = a0
        for _ in range(n - 1):
            self.x = _cos(a) * r + cx
            self.y = _sin(a) * r + cy
            self.add(self.pen)
            a = step + a
        self.x = _cos(a1) * r + cx
        self.y = _sin(a1) * r + cy
        self.add(self.pen)

    def run(self, spec: bytes) -> None:
        size = len(spec)

        def byte(i: int) -> int:
            if i < size:
                return spec[i]
            self.problem("specification has no terminating 0 inside its record")
            return 0

        if size and spec[0] == 5 and self.rules.leading_push_lifts_pen:
            self.pen = False  # viewer rules: a leading push starts with the pen up
        i = 0
        b = byte(0)
        while b != 0:
            length, op = (b >> 4) & 0xF, b & 0xF
            last = i  # index of the last byte this command uses
            if length:
                if self.skip:
                    self.skip = False
                else:
                    dx, dy = DIRECTIONS[op]
                    self.move_to(dx * self.sx * length + self.x, dy * self.sy * length + self.y, self.pen)
            elif op in (1, 2, 5, 6):
                if self.skip:
                    self.skip = False
                elif op == 1:
                    self.pen = True
                    if self.rules.pen_down_dots:
                        # right after a pop, AutoCAD marks the point where the pen was before the pop
                        px, py = self._pre_pop if self._pre_pop is not None else (self.x, self.y)
                        self.dots.append(Dot(px, py))
                elif op == 2:
                    self.pen = False
                elif op == 5:
                    self.push(self.x, self.y)
                else:
                    before = (self.x, self.y)
                    x, y = self.pop()
                    self.move_to(x, y, False)
                    self._pre_pop = before
            elif op in (3, 4):
                last = i + 1
                if self.skip:
                    self.skip = False
                else:
                    n = float(byte(i + 1))
                    if op == 3:
                        if n == 0:
                            self.problem("code 3 divides the scale by 0")
                        self.sx = _div(self.sx, n)
                        self.sy = _div(self.sy, n)
                    else:
                        self.sx = n * self.sx
                        self.sy = n * self.sy
            elif op == 7:
                last = self._subshape(i, byte)
            elif op == 8:
                last = i + 2
                if self.skip:
                    self.skip = False
                else:
                    self.move_to(_s8(byte(i + 1)) * self.sx + self.x, _s8(byte(i + 2)) * self.sy + self.y,
                                 self.pen)
            elif op == 9:
                p = i
                while True:
                    dx, dy = _s8(byte(p + 1)), _s8(byte(p + 2))
                    p += 2
                    if dx == 0 and dy == 0:
                        break
                    if not self.skip:
                        self.move_to(dx * self.sx + self.x, dy * self.sy + self.y, self.pen)
                last = p
                self.skip = False
            elif op == 10:
                last = i + 2
                if self.skip:
                    self.skip = False
                else:
                    self._octant_arc(byte(i + 1), byte(i + 2))
            elif op == 11:
                last = i + 5
                if self.skip:
                    self.skip = False
                else:
                    self._fractional_arc(*(byte(i + k) for k in range(1, 6)))
            elif op == 12:
                last = i + 3
                if self.skip:
                    self.skip = False
                else:
                    self._bulge(_s8(byte(i + 1)), _s8(byte(i + 2)), _s8(byte(i + 3)))
            elif op == 13:
                p = i
                while True:
                    dx, dy = _s8(byte(p + 1)), _s8(byte(p + 2))
                    if dx == 0 and dy == 0:
                        p += 2
                        break
                    p += 3
                    if not self.skip:
                        self._bulge(dx, dy, _s8(byte(p)))
                last = p
                self.skip = False
            elif op == 14:
                self.skip = True
            # op 15: not handled; one byte, skip flag untouched
            i = last + 1
            b = byte(i)

    def _subshape(self, i: int, byte) -> int:
        kind = self.font.kind
        extended = kind == BIGFONT and byte(i + 1) == 0
        if kind == UNIFONT:
            last = i + 2
        elif extended:
            last = i + 7
        else:
            last = i + 1
        if self.skip:
            self.skip = False
            return last
        if kind == UNIFONT:
            code = (byte(i + 1) << 8) | byte(i + 2)
        elif extended:
            code = byte(i + 2) | (byte(i + 3) << 8)
            info = self.font.info
            if not self.rules.subshape_state_on_stack and (info.width_ref == 0 or info.height_ref == 0):
                self.problem("extended subshape in a font without a nominal size (ignored)")
                return last
            saved = (self.x, self.y, self.sx, self.sy)
            if self.rules.subshape_state_on_stack:
                self.push(self.x, self.y)
                self.push(self.sx, self.sy)
            self.x = float(_s8(byte(i + 4)))
            self.y = float(_s8(byte(i + 5)))
            self._pre_pop = None
            self.sx = _div(float(_s8(byte(i + 6))), info.width_ref) * self.sx
            self.sy = _div(float(_s8(byte(i + 7))), info.height_ref) * self.sy
        else:
            code = byte(i + 1)
        glyph, owner, k = self.font.lookup(code), self.font, 1.0
        if glyph is None and self.fallback is not None and self.fallback is not self.font:
            glyph, owner, k = self.fallback.lookup(code), self.fallback, self.fallback_scale
        if glyph is None:
            self.problem(f"subshape {code} not found (ignored)")
        elif self.depth >= MAX_SUBSHAPE_DEPTH:
            self.problem("subshape nesting too deep (stopped)")
        elif self.subshape_calls >= MAX_SUBSHAPE_CALLS:
            self.problem(f"more than {MAX_SUBSHAPE_CALLS} subshape calls (stopped)")
        else:
            self.subshape_calls += 1
            self.pen = True
            self.depth += 1
            font, self.font = self.font, owner  # the subshape's own commands follow its font's layout
            self.sx, self.sy = self.sx * k, self.sy * k
            self.run(glyph.spec)
            self.sx, self.sy = self.sx / k, self.sy / k
            self.font = font
            self.depth -= 1
        if extended:
            if self.rules.subshape_state_on_stack:
                self.sx, self.sy = self.pop()
                self.x, self.y = self.pop()
            else:
                self.x, self.y, self.sx, self.sy = saved
            self._pre_pop = None
        return last

    def _octant_arc(self, radius: int, octant: int) -> None:
        if octant & 7 == 0 and self.style_kind == SHAPES and not self.rules.zero_octants_circle_in_shapes:
            return  # AutoCAD: a count of 0 adds nothing when the style's main font is a shapes font
        r = radius * self.sy
        count = octant & 7 or 8
        a0 = ((octant >> 4) & 7) * QUARTER_PI
        clockwise = octant > 0x7F
        a1 = a0 - count * QUARTER_PI if clockwise else count * QUARTER_PI + a0
        cx = self.x - _cos(a0) * r
        cy = self.y - _sin(a0) * r
        self.arc(cx, cy, r, a0, a1, clockwise)

    def _fractional_arc(self, start_offset, end_offset, r_hi, r_lo, octant) -> None:
        r = (r_hi * 256.0 + r_lo) * self.sy
        count, start = octant & 7, (octant >> 4) & 7
        if octant == 0:
            count = 8
        clockwise = octant >= 0x80
        if self.rules.whole_degree_fractions:  # AutoCAD: offsets rounded to whole degrees
            so = math.floor(start_offset * 45 / 256 + 0.5)
            eo = math.floor(end_offset * 45 / 256 + 0.5)
            if not clockwise:
                d0 = start * 45 + so
                d1 = (count + start) * 45 if end_offset == 0 else ((count - 1) + start) * 45 + eo
            else:
                d0 = start * 45 - so
                d1 = (start - count) * 45 if end_offset == 0 else ((start - count) + 1) * 45 - eo
            a0, a1 = math.radians(d0), math.radians(d1)
        else:
            if not clockwise:
                a0 = (start_offset * INV_256 + start) * QUARTER_PI
                if end_offset == 0:
                    end = float(count + start)
                else:
                    end = end_offset * INV_256 + float((count - 1) + start)
            else:
                a0 = (start - start_offset * INV_256) * QUARTER_PI
                if end_offset == 0:
                    end = float(start - count)
                else:
                    end = float((start - count) + 1) - end_offset * INV_256
            a1 = end * QUARTER_PI
        cx = self.x - _cos(a0) * r
        cy = self.y - _sin(a0) * r
        self.arc(cx, cy, r, a0, a1, clockwise)

    def _bulge(self, dx: int, dy: int, bulge: int) -> None:
        if bulge == 0:
            self.move_to(dx * self.sx + self.x, dy * self.sy + self.y, self.pen)
            return
        sdy = dy * self.sy
        sdx = dx * self.sx
        cx, cy, r, a0, a1, clockwise = bulge_arc(sdx, sdy, float(bulge), self.rules.exact_bulge_centres)
        if not self.rules.degenerate_arcs_ignored and (math.isnan(r) or math.isnan(cx) or math.isnan(cy)):
            self.problem("bulge arc is degenerate (NaN), as in the viewer")
        self.arc(cx + self.x, cy + self.y, r, a0, a1, clockwise)


def interpret(font: ShxFont, glyph: Glyph, rules: Rules = VIEWER, fallback: Optional[ShxFont] = None,
              fallback_scale: float = 1.0) -> Interpreter:
    """Run one glyph and return the interpreter with its outputs."""
    it = Interpreter(font, glyph.code, rules, fallback, fallback_scale)
    it.run(glyph.spec)
    return it


def bounding_box(points) -> Optional[Box]:
    """Plain min/max box of (x, y) pairs, or None for no points."""
    points = list(points)
    if not points:
        return None
    xs = [p[0] for p in points]
    ys = [p[1] for p in points]
    return Box(min(xs), min(ys), max(xs), max(ys))
