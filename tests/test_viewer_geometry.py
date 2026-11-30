# Copyright (c) 2026 Tibor Váncza
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was
# not distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""The viewer's glyph interpretation and boxes."""
import math
import unittest

from shxtoolkit import ShxFont
from shxtoolkit.interpreter import ARC_STEP, DIRECTIONS, Box, arc_step_count, bulge_arc, truncate_int32
from shxtoolkit.viewer import build_glyph, font_box, glyph_geometry

from .helpers import (BULGE, BULGES, DIV, FRAC, MUL, OCT, PEN_DOWN, PEN_UP, POP, PUSH, SKIP, SUB, XY, XYS,
                      bigfont, s8, shapes_font, unifont, vec)

SQUARE = [PEN_DOWN, vec(10, 0), vec(10, 4), vec(10, 8), vec(10, 12), 0]


def geom(spec, extra=(), **kw):
    font = ShxFont(shapes_font([(65, "A", spec)] + list(extra), **kw))
    return glyph_geometry(font, 65)


def xy(g):
    return [(round(p.x, 9), round(p.y, 9), p.pen) for p in g.points]


class VectorTests(unittest.TestCase):
    def test_direction_table(self):
        self.assertEqual(DIRECTIONS[1], (1.0, 0.5))
        self.assertEqual(DIRECTIONS[11], (-0.5, -1.0))

    def test_square_points_and_box(self):
        g = geom(SQUARE)
        self.assertEqual(xy(g), [(0, 0, False), (10, 0, True), (10, 10, True), (0, 10, True), (0, 0, True)])
        self.assertEqual(g.box, Box(0, 0, 10, 10))
        self.assertEqual(g.advance, 0)

    def test_pen_starts_down_and_origin_is_not_in_the_box(self):
        g = geom([vec(4, 0), 0])  # draws (0,0)->(4,0); only the end point counts
        self.assertEqual(g.box, Box(4, 0, 4, 0))

    def test_pen_up_start_point_is_excluded(self):  # checked against the viewer's display
        g = geom([PEN_UP, XY, s8(-10), 5, PEN_DOWN, XY, 15, 0, 0])
        self.assertEqual(g.box, Box(5, 5, 5, 5))

    def test_no_ink(self):
        g = geom([PEN_UP, vec(3, 0), 0])
        self.assertFalse(g.ink)
        self.assertIsNone(g.box)
        self.assertEqual(g.advance, 3)


class CommandTests(unittest.TestCase):
    def test_scale_codes(self):
        g = geom([MUL, 3, vec(2, 0), DIV, 2, vec(2, 0), 0])
        self.assertEqual([p.x for p in g.points], [0, 6, 9])

    def test_push_pop_adds_a_pen_up_point(self):
        g = geom([PEN_DOWN, PUSH, vec(5, 0), POP, vec(5, 4), 0])
        self.assertEqual(xy(g), [(0, 0, False), (5, 0, True), (0, 0, False), (0, 5, True)])

    def test_xy_lists(self):
        g = geom([XY, 3, s8(-2), XYS, 1, 1, 2, 0, 0, 0, 0])
        self.assertEqual([(p.x, p.y) for p in g.points], [(0, 0), (3, -2), (4, -1), (6, -1)])

    def test_skip_next_command(self):
        g = geom(SQUARE[:-1] + [SKIP, vec(10, 2), 0])
        self.assertEqual(len(g.points), 5)

    def test_skip_consumes_operands(self):
        g = geom([SKIP, XY, 50, 50, vec(1, 0), 0])
        self.assertEqual([(p.x, p.y) for p in g.points], [(0, 0), (1, 0)])

    def test_double_skip_skips_only_one(self):
        g = geom([SKIP, SKIP, vec(1, 0), vec(2, 0), 0])
        self.assertEqual([p.x for p in g.points], [0, 2])

    def test_code_15_keeps_a_pending_skip(self):
        g = geom([SKIP, 15, vec(1, 0), vec(2, 0), 0])
        self.assertEqual([p.x for p in g.points], [0, 2])

    def test_leading_push_starts_with_the_pen_up(self):
        g = geom([PUSH, vec(10, 0), POP, PEN_DOWN, vec(10, 4), 0])
        self.assertEqual(g.box, Box(0, 10, 0, 10))


class ArcTests(unittest.TestCase):
    def test_octant_byte_zero_count_is_a_full_circle(self):  # B6a
        g = geom([PEN_UP, XY, 0, 5, PEN_DOWN, OCT, 5, 0x40, 0])
        n = arc_step_count(math.pi, math.pi + 2 * math.pi, False)
        self.assertEqual(len(g.points), 2 + n)
        self.assertAlmostEqual(g.box.min_x, 0, places=9)
        self.assertAlmostEqual(g.box.max_x, 10, places=9)
        self.assertAlmostEqual(g.box.max_y, 10, places=9)

    def test_fractional_arc_zero_count_draws_one_point(self):  # B6b
        g = geom([PEN_UP, XY, 0, 5, PEN_DOWN, FRAC, 0, 0, 0, 5, 0x40, 0])
        self.assertEqual(len(g.points), 3)
        for got, want in zip(g.box, (0, 5, 0, 5)):
            self.assertAlmostEqual(got, want, places=9)

    def test_samples_every_5_degrees(self):
        self.assertAlmostEqual(ARC_STEP, math.radians(5))
        self.assertEqual(arc_step_count(0.0, 1.0, False), 12)   # 1 rad / 5 deg = 11.46 -> 11 + 1
        self.assertEqual(arc_step_count(1.0, 0.0, True), 12)
        self.assertEqual(arc_step_count(6.0, 1.0, False), 15)   # wraps through 2*pi: (1 - (6 - 2pi)) / step = 14.7
        self.assertEqual(arc_step_count(1.0, 1.0, False), 1)  # zero sweep: only the end point

    def test_clockwise_octant_arc(self):
        g = geom([PEN_DOWN, OCT, 4, 0x82, 0])  # radius 4, start octant 0, 2 octants clockwise
        end = g.points[-1]
        self.assertAlmostEqual(end.x, -4, places=9)
        self.assertAlmostEqual(end.y, -4, places=9)

    def test_radius_is_scaled(self):
        n = geom([MUL, 2, PEN_DOWN, OCT, 3, 0x04, 0])  # 4 octants, ccw, radius 3 * 2
        self.assertAlmostEqual(n.points[-1].x, -12, places=9)

    def test_bulge_semicircle(self):
        cx, cy, r, a0, a1, cw = bulge_arc(10.0, 0.0, 127.0)
        self.assertAlmostEqual(cx, 5)
        self.assertAlmostEqual(r, 5)
        self.assertFalse(cw)

    def test_bulge_zero_is_a_line_and_degenerate_bulge_is_reported(self):
        self.assertEqual(geom([BULGE, 3, 4, 0, 0]).box, Box(3, 4, 3, 4))
        g = geom([BULGE, 0, 0, 50, 0])
        self.assertTrue(any("NaN" in p for p in g.problems))

    def test_bulge_list(self):
        g = geom([BULGES, 10, 0, 127, 0, 10, 0, 0, 0, 0])
        self.assertAlmostEqual(g.points[-1].x, 10)
        self.assertAlmostEqual(g.points[-1].y, 10)


class SubshapeTests(unittest.TestCase):
    def test_shapes_subshape_shares_state(self):  # a scale set in the subshape persists
        font = ShxFont(shapes_font([(71, "G", [MUL, 2, vec(5, 0), 0]), (70, "F", [SUB, 71, vec(5, 4), 0])]))
        g = glyph_geometry(font, 70)
        self.assertEqual(g.box, Box(10, 0, 10, 10))

    def test_missing_subshape_is_ignored(self):
        g = geom([SUB, 99, vec(1, 0), 0])
        self.assertEqual(g.box, Box(1, 0, 1, 0))
        self.assertTrue(g.problems)

    def test_unifont_subshape_code_is_big_endian(self):
        font = ShxFont(unifont([(0x2205, "dia", [vec(3, 0), 0]), (0x41, "A", [SUB, 0x22, 0x05, 0])]))
        self.assertEqual(glyph_geometry(font, 0x41).box, Box(3, 0, 3, 0))

    def test_extended_bigfont_subshape(self):
        # info: height 10, 0, modes 2, width 10, 0; subshape drawn at (2,3) with w = h = 5 -> scale 0.5
        font = ShxFont(bigfont([(b"\x10\xfd", "part", [vec(4, 0), 0]),
                                (b"A\x00", "A", [SUB, 0, 0xFD, 0x10, 2, 3, 5, 5, vec(1, 0), 0])],
                               info=(10, 0, 2, 10, 0)))
        g = glyph_geometry(font, 0x41)
        self.assertEqual([(p.x, p.y) for p in g.points], [(0, 0), (4, 3), (1, 0)])  # restored afterwards

    def test_self_reference_is_capped(self):
        g = geom([SUB, 65, 0])
        self.assertTrue(any("too deep" in p for p in g.problems))


class GuardTests(unittest.TestCase):
    def test_missing_terminator(self):
        g = geom([vec(1, 0), vec(1, 0)])
        self.assertTrue(any("terminating" in p for p in g.problems))
        self.assertEqual(len(g.points), 3)

    def test_divide_by_zero_is_reported(self):
        g = geom([DIV, 0, vec(1, 0), 0])
        self.assertTrue(any("by 0" in p for p in g.problems))

    def test_nan_point_resets_the_maximum(self):  # a NaN point replaces the maximum but not the minimum
        g = geom([vec(5, 0), DIV, 0, PEN_DOWN, MUL, 0, vec(1, 0), DIV, 1, 0])
        self.assertTrue(math.isnan(g.raw_box.max_x))
        self.assertEqual(g.raw_box.min_x, 5)

    def test_truncate_int32(self):
        self.assertEqual((truncate_int32(2.9), truncate_int32(-2.9), truncate_int32(math.nan), truncate_int32(math.inf)), (2, -2, 0, 0))


class FontBoxTests(unittest.TestCase):
    def test_union_of_inked_glyphs(self):
        font = ShxFont(shapes_font([(65, "A", SQUARE), (66, "B", [PEN_UP, XY, s8(-10), 5, PEN_DOWN, XY, 15, 0, 0]),
                                    (67, "C", [PEN_UP, vec(15, 0), 0])]))
        self.assertEqual(font_box(font), Box(0, 0, 10, 10))  # pen-up start left out: x does not reach -10

    def test_prebuilt_geometries_give_the_same_box(self):
        font = ShxFont(shapes_font([(65, "A", SQUARE), (66, "B", [PEN_DOWN, vec(3, 8), vec(12, 4), 0])]))
        built = [build_glyph(font, g) for g in font.glyphs()]
        self.assertEqual(font_box(font, built), font_box(font))
        self.assertEqual(font_box(font, built), Box(-3, 0, 10, 12))


if __name__ == "__main__":
    unittest.main()
