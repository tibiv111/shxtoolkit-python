# Copyright (c) 2026 Tibor Váncza
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was
# not distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""Glyphs under AutoCAD's rules, on small generated fonts."""
import math
import unittest

from shxtoolkit import Arc, Box, Line, ShxFont, glyph_outline

from .helpers import (BULGE, DIV, FRAC, OCT, PEN_DOWN, PEN_UP, POP, PUSH, SUB, XY, bigfont, s8, shapes_font, unifont,
                      vec)

SQUARE = [PEN_DOWN, vec(10, 0), vec(10, 4), vec(10, 8), vec(10, 12), 0]


def shapes(spec, extra=()):
    return glyph_outline(ShxFont(shapes_font([(65, "A", spec)] + list(extra))), 65)


def uni(spec):
    return glyph_outline(ShxFont(unifont([(65, "A", spec)])), 65)


class BoxAssertions(unittest.TestCase):
    def assertBox(self, got, want, places=9):
        self.assertIsNotNone(got)
        for g, w in zip(got, want):
            self.assertAlmostEqual(g, w, places=places)


class DrawnInkTests(BoxAssertions):
    def test_start_point_after_a_pen_up_move_counts(self):  # the viewer's box leaves it out
        g = shapes([PEN_UP, XY, s8(-10), 5, PEN_DOWN, XY, 15, 0, 0])
        self.assertEqual(g.extents(), Box(-10, 5, 5, 5))
        self.assertEqual(g.segments, (Line(-10, 5, 5, 5),))

    def test_origin_counts(self):
        self.assertEqual(shapes([vec(4, 0), 0]).extents(), Box(0, 0, 4, 0))

    def test_square_and_end_position(self):
        g = shapes(SQUARE[:-1] + [PEN_UP, vec(12, 0), 0])
        self.assertEqual(g.extents(), Box(0, 0, 10, 10))
        self.assertEqual(g.end, (12, 0))
        self.assertEqual(g.polylines(), [[(0, 0), (10, 0), (10, 10), (0, 10), (0, 0)]])

    def test_pen_down_marks_a_dot(self):
        g = shapes([PEN_UP, XY, 3, 4, PEN_DOWN, PEN_UP, vec(5, 0), 0])
        self.assertEqual(g.extents(), Box(3, 4, 3, 4))
        self.assertIsNone(g.ink_box())  # a dot is not ink

    def test_pen_down_marks_a_dot_even_when_already_down(self):
        g = shapes([PEN_DOWN, PEN_UP, XY, 5, 5, 0])
        self.assertEqual(g.extents(), Box(0, 0, 0, 0))

    def test_leading_push_keeps_the_pen_down(self):  # unlike the viewer, which starts with the pen up
        g = shapes([PUSH, vec(10, 0), POP, 0])
        self.assertEqual(g.extents(), Box(0, 0, 10, 0))


class ArcTests(BoxAssertions):
    def test_quarter_arc_box_is_the_chord_sagitta_rectangle(self):
        g = shapes([PEN_DOWN, OCT, 8, 0x02, 0])  # radius 8, from 0 deg, 2 octants ccw: centre (-8, 0)
        s = 8 * (1 - math.cos(math.pi / 4)) * math.cos(math.pi / 4)
        self.assertBox(g.extents(), (-8, 0, s, 8 + s))
        self.assertBox(g.ink_box(), (-8, 0, 0, 8))  # the arc itself

    def test_arc_over_half_a_circle_counts_with_its_circle(self):
        g = shapes([PEN_DOWN, OCT, 5, 0x06, 0])  # 6 octants: 270 degrees around (-5, 0)
        self.assertBox(g.extents(), (-10, -5, 0, 5))
        self.assertBox(g.ink_box(), (-10, -5, 0, 5))

    def test_count_zero_is_a_circle_in_unifonts_only(self):
        spec = [PEN_UP, XY, 0, 5, PEN_DOWN, OCT, 5, 0x40, 0]  # start 180 deg, count 0, around (5, 5)
        self.assertBox(uni(spec).extents(), (0, 0, 10, 10))
        self.assertEqual(shapes(spec).extents(), Box(0, 5, 0, 5))  # shapes font: only the dot

    def test_full_circle_from_every_start_octant(self):  # 2*pi must not round down to a point (octant 5)
        for start in range(8):
            with self.subTest(start=start):
                g = uni([PEN_DOWN, OCT, 5, start << 4, 0])
                self.assertAlmostEqual(g.extents().width, 10, places=9)
                self.assertAlmostEqual(g.ink_box().height, 10, places=9)
                self.assertGreater(len(g.polylines()[0]), 60)

    def test_arcs_are_drawn_with_the_pen_up(self):
        g = shapes([PEN_UP, OCT, 4, 0x04, 0])
        self.assertEqual(len(g.segments), 1)
        self.assertIsInstance(g.segments[0], Arc)

    def test_fractional_offsets_are_whole_degrees(self):
        g = shapes([PEN_DOWN, FRAC, 108, 0, 0, 18, 0x62, 0])  # starts 108/256 of an octant after 270 deg
        arc = g.segments[0]
        self.assertAlmostEqual(math.degrees(arc.start), 289)   # 270 + round(18.98)
        self.assertAlmostEqual(math.degrees(arc.end), 360)

    def test_polyline_follows_a_clockwise_arc_from_its_start(self):
        g = shapes([PEN_DOWN, OCT, 4, 0x82, 0])  # radius 4, from 0 deg, 2 octants clockwise
        line = g.polylines(max_angle_degrees=45)[0]
        self.assertBox(line[0] + line[-1], (0, 0, -4, -4))
        self.assertEqual(len(line), 3)

    def test_an_arc_turning_back_is_boxed_with_the_one_before(self):
        # half circle counter-clockwise from 90 to 270 degrees, then back clockwise from 270 to 90: both drawn
        # on the left, but AutoCAD boxes the pair as one 360-degree arc, so the box takes the whole circle
        g = uni([PEN_DOWN, OCT, 4, 0x24, OCT, 4, 0xE4, 0])
        self.assertBox(g.extents(), (-4, -8, 4, 0))
        self.assertBox(g.ink_box(), (-4, -8, 0, 0))  # the ink stays on the left

    def test_arcs_turning_the_same_way_are_not_joined(self):
        # two quarter circles counter-clockwise (90 to 180, then 180 to 270), boxed one by one: each
        # chord-sagitta rectangle reaches past the circle. Joined, they would box as the half circle (-4, -8, 0, 0).
        g = uni([PEN_DOWN, OCT, 4, 0x22, OCT, 4, 0x42, 0])
        k = 2 * math.sqrt(2) - 2  # the x and y parts of a quarter circle's sagitta, 4 (1 - cos 45) / sqrt 2
        self.assertBox(g.extents(), (-4 - k, -8 - k, 0, k))


class PopTests(BoxAssertions):
    def test_pen_down_right_after_a_pop_marks_where_the_pen_was(self):
        # push at (0,0), pen-up move to (5,-6), pop back to (0,0), pen down: the point counts at (5,-6)
        g = shapes([PEN_UP, PUSH, XY, 5, s8(-6), POP, PEN_DOWN, vec(2, 0), 0])
        self.assertBox(g.extents(), (0, -6, 5, 0))
        self.assertEqual(g.segments, (Line(0, 0, 2, 0),))

    def test_a_move_between_pop_and_pen_down_cancels_it(self):
        g = shapes([PEN_UP, PUSH, XY, 5, s8(-6), POP, XY, 1, 0, PEN_DOWN, vec(2, 0), 0])
        self.assertBox(g.extents(), (1, 0, 3, 0))


class SubshapeTests(unittest.TestCase):
    def test_subshape_is_drawn_in_place(self):
        font = ShxFont(shapes_font([(66, "B", [vec(5, 0), 0]), (65, "A", [SUB, 66, vec(5, 4), 0])]))
        self.assertEqual(glyph_outline(font, 65).extents(), Box(0, 0, 5, 5))

    def test_glyphs_calling_each_other_repeatedly_are_stopped(self):  # without a limit: 2**32 runs
        font = ShxFont(shapes_font([(65, "A", [SUB, 65, SUB, 65, vec(1, 0), 0])]))
        self.assertTrue(any("subshape calls" in p for p in glyph_outline(font, 65).problems))


# Extended big font: info height 8, width 8; subshape S (code 0x41) and glyph G (code 0x42).
def extended(sub_spec, glyph_spec, info=(8, 0, 0, 8, 0)):
    font = ShxFont(bigfont([(b"A\x00", "S", sub_spec), (b"B\x00", "G", glyph_spec)], info=info))
    return glyph_outline(font, 0x42)


EXT_S = [SUB, 0, 0x41, 0, 2, 3, 8, 8]  # subshape S at (2, 3), at the font's own size


class ExtendedSubshapeTests(unittest.TestCase):
    def test_position_and_scale_come_back_even_after_extra_pops(self):
        g = extended([PEN_DOWN, vec(4, 0), POP, POP, 0], [PEN_UP, vec(5, 0), PEN_DOWN] + EXT_S + [vec(1, 0), 0])
        self.assertIn(Line(5, 0, 6, 0), g.segments)
        self.assertEqual(g.end, (6, 0))

    def test_a_font_without_a_nominal_size_ignores_them(self):  # would scale by infinity
        g = extended([PEN_DOWN, vec(4, 0), 0], [PEN_DOWN] + EXT_S + [vec(1, 0), 0], info=(8, 0, 0, 0, 0))
        self.assertEqual(g.segments, (Line(0, 0, 1, 0),))
        self.assertTrue(any("nominal size" in p for p in g.problems))

    def test_pen_down_after_one_marks_the_current_point(self):  # not the point before an earlier pop
        g = extended([0], [PEN_UP, PUSH, XY, 5, s8(-6), POP] + EXT_S + [PEN_DOWN, 0])
        self.assertEqual(g.extents(), Box(0, 0, 0, 0))


class BulgeTests(unittest.TestCase):
    def test_a_scaled_down_bulge_keeps_its_centre(self):
        full = shapes([PEN_DOWN, BULGE, 100, 0, 64, 0])
        small = shapes([DIV, 100, DIV, 100, PEN_DOWN, BULGE, 100, 0, 64, 0])  # a chord of 0.01
        for a, b in zip(small.extents(), full.extents()):
            self.assertAlmostEqual(a, b / 10000, places=12)


class MalformedTests(unittest.TestCase):
    def test_zero_length_bulge_arc_is_ignored_and_the_pen_stays(self):  # would make the pen position NaN
        g = shapes([PEN_DOWN, BULGE, 0, 0, 40, vec(1, 0), 0])
        self.assertEqual(g.end, (1, 0))
        self.assertEqual(g.extents(), Box(0, 0, 1, 0))
        self.assertTrue(any("degenerate arc" in p for p in g.problems))

    def test_arcs_at_an_infinite_scale_are_ignored_and_the_pen_stays(self):
        # dividing the scale by 0 makes the following arcs infinite: they are skipped and the pen stays put
        for arc in ([OCT, 1, 0x12], [FRAC, 0, 0, 0, 1, 0x12]):
            g = shapes([PEN_DOWN, vec(2, 0), DIV, 0] + arc + [PEN_DOWN, 0])
            self.assertEqual(g.end, (2, 0))
            self.assertEqual(g.extents(), Box(0, 0, 2, 0))
            self.assertTrue(any("degenerate arc" in p for p in g.problems))


if __name__ == "__main__":
    unittest.main()
