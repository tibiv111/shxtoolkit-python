# Copyright (c) 2026 Tibor Váncza
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was
# not distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""Text under AutoCAD's rules, on small generated fonts."""
import math
import unittest

from dataclasses import replace

from shxtoolkit import Box, ShxFont, TextStyle, encode_text, fit_text, measure_codes, measure_text, reference_height

from .helpers import PEN_DOWN, PEN_UP, SUB, XY, bigfont, s8, shapes_font, unifont, vec

SQUARE10 = [PEN_DOWN, vec(10, 0), vec(10, 4), vec(10, 8), vec(10, 12)]
A = (65, "A", SQUARE10 + [PEN_UP, vec(12, 0), 0])                       # 10 x 10, advance 12
B = (66, "B", [PEN_DOWN, vec(10, 4), PEN_UP, XY, 6, s8(-8), 0])          # stem 0..10, ends at (6, 2)
D = (68, "D", [PEN_DOWN, XY, 10, 10, PEN_UP, XY, 2, s8(-10), 0])         # diagonal, ends at (12, 0)
Q = (63, "?", [PEN_DOWN, vec(4, 0), PEN_UP, vec(2, 0), 0])               # stands in for missing characters
INFO = (10, 2, 0, 0)  # above 10, below 2


def font(*extra, version="1.0"):
    return ShxFont(shapes_font([A, B, D, Q] + list(extra), info=INFO, version=version))


class BoxAssertions(unittest.TestCase):
    def assertBox(self, got, want, places=9):
        self.assertIsNotNone(got)
        for g, w in zip(got, want):
            self.assertAlmostEqual(g, w, places=places)


class PlacementTests(BoxAssertions):
    def test_height_scales_by_above(self):
        m = measure_text(TextStyle(font(), height=2.5), "A")
        self.assertBox(m.extents(), (0, 0, 2.5, 2.5))
        self.assertAlmostEqual(m.advance, 3.0)

    def test_next_glyph_starts_where_the_pen_stopped(self):  # x and y carry over
        m = measure_text(TextStyle(font()), "BA")
        self.assertBox(m.extents(), (0, 0, 1.6, 1.2))
        self.assertEqual([g.origin for g in m.glyphs], [(0, 0), (0.6000000000000001, 0.2)])

    def test_missing_character_is_drawn_as_question_mark(self):
        m = measure_text(TextStyle(font()), "Z")
        self.assertEqual([code for _, code in m.missing], [0x5A])
        self.assertBox(m.extents(), (0, 0, 0.4, 0))

    def test_line_box(self):
        m = measure_text(TextStyle(font(), height=2), "A")
        self.assertBox(m.line_box(), (0, -0.4, 2.4, 2))

    def test_lines(self):
        lines = measure_text(TextStyle(font()), "A").lines()
        self.assertEqual(len(lines), 1)
        self.assertBox(lines[0][2], (1, 1))


class TransformTests(BoxAssertions):
    def measure(self, text="A", rotation=0.0, position=(0.0, 0.0), **style):
        m = measure_text(TextStyle(font(), **style), text)
        return m.extents(rotation, position), m.ink_box(rotation, position)

    def test_width_factor(self):
        self.assertBox(self.measure(width_factor=0.5)[0], (0, 0, 0.5, 1))

    def test_oblique_is_a_tan_shear(self):
        extents, ink = self.measure(oblique_degrees=45)
        self.assertBox(extents, (0, 0, 2, 1))  # sin would give 1.707
        self.assertBox(ink, (0, 0, 2, 1))

    def test_backward_and_upside_down_mirror_at_the_insertion_point(self):
        self.assertBox(self.measure(backward=True)[0], (-1, 0, 0, 1))
        self.assertBox(self.measure(upside_down=True)[0], (0, -1, 1, 0))

    def test_rotation_and_position(self):
        self.assertBox(self.measure(rotation=90, position=(5, 5))[0], (4, 5, 5, 6))

    def test_extents_box_the_rotated_corners_ink_box_is_tight(self):
        extents, ink = self.measure("D", rotation=45)
        r = math.sqrt(0.5)
        self.assertBox(extents, (-r, 0, r, 2 * r))
        self.assertBox(ink, (0, 0, 0, 2 * r))


class EncodingTests(unittest.TestCase):
    def codes(self, text, style):
        return [code for _, code in encode_text(text, style)]

    def test_unifont_codes(self):
        st = TextStyle(ShxFont(unifont([A, Q])))
        self.assertEqual(self.codes("%%d%%P%%c", st), [0xB0, 0xB1, 0x2205])
        self.assertEqual(self.codes("%%%%%065%%uA", st), [0x25, 65, 65])  # %%u is a toggle
        self.assertEqual(self.codes("\\U+00C4°", st), [0xC4, 0xB0])

    def test_shapes_symbols_use_256_258_then_127_129_in_version_1_0(self):
        with_256 = font((256, "deg", [vec(1, 0), 0]), (127, "old", [vec(1, 0), 0]))
        only_127 = font((127, "old", [vec(1, 0), 0]))
        only_127_v11 = font((127, "old", [vec(1, 0), 0]), version="1.1")
        self.assertEqual(self.codes("%%d°", TextStyle(with_256)), [256, 256])
        self.assertEqual(self.codes("%%d", TextStyle(only_127)), [127])
        self.assertEqual(self.codes("%%d", TextStyle(only_127_v11)), [0xB0])  # then missing: drawn as "?"

    def test_shapes_fonts_use_the_drawing_code_page(self):
        st = TextStyle(font())
        self.assertEqual(self.codes("€Ж", st), [0x80, 0x3F])  # Cyrillic is not in code page 1252
        self.assertEqual(self.codes("\x81\x9d", st), [0x81, 0x9D])  # C1 controls: their own bytes (missing here)


class BigFontTests(unittest.TestCase):
    def setUp(self):
        self.main = ShxFont(unifont([A, Q], info=(10, 2, 0, 0, 0, 0)))
        big_square = [PEN_DOWN, XY, 20, 0, XY, 0, 20, XY, s8(-20), 0, XY, 0, s8(-20)]  # 20 x 20
        self.big = ShxFont(bigfont([(b"\xa0\x82", "a", big_square + [0]),        # cp932 0x82A0 = 'あ'
                                    (b"\x82\xa0", "raw", [SUB, 65, 0])],         # subshape from the main font
                                   info=(20, 0, 2, 0), ranges=((0x81, 0x9F),)))

    def test_double_byte_character_in_the_drawing_code_page(self):
        st = TextStyle(self.main, self.big, code_page="cp932")
        (f, code), = encode_text("あ", st)
        self.assertIs(f, self.big)
        self.assertEqual(code, 0xA082)
        self.assertEqual(measure_text(st, "あ").extents(), Box(0, 0, 1, 1))  # scaled by the big font's above

    def test_cjk_text_in_code_page_1252_is_drawn_as_question_mark(self):
        m = measure_text(TextStyle(self.main, self.big), "あ")
        self.assertEqual(m.missing, ((self.main, 0x3042),))

    def test_m_escape_holds_a_character_when_the_bytes_are_one(self):
        st = TextStyle(self.main, self.big)
        self.assertEqual(encode_text("\\M+182A0", st), [(self.main, 0x3042)])  # 'あ': main font, then "?"
        self.assertEqual(measure_text(st, "\\M+182A0").missing, ((self.main, 0x3042),))
        st932 = TextStyle(self.main, self.big, code_page="cp932")
        self.assertEqual(encode_text("\\M+182A0", st932), [(self.big, 0xA082)])

    def test_m_escape_goes_raw_to_the_big_font_otherwise(self):
        st = TextStyle(self.main, self.big)
        self.assertEqual(encode_text("\\M+1A082", st), [(self.big, 0x82A0)])  # not a cp932 character

    def test_m_escape_of_a_user_defined_character_is_a_question_mark(self):
        st = TextStyle(self.main, self.big, code_page="cp950")
        text = "\\M+1F040\\M+2FA40\\M+3C9A1\\M+5AAA1"  # Japanese, Traditional Chinese, Korean, Simplified Chinese
        self.assertEqual(encode_text(text, st), [(self.main, 0x3F)] * 4)

    def test_missing_subshape_comes_from_the_main_font_at_its_size(self):
        m = measure_text(TextStyle(self.main, self.big), "\\M+1A082")
        self.assertEqual(m.extents(), Box(0, 0, 1, 1))  # main 'A' is 10 of 10 units: one text height


class ReferenceHeightTests(unittest.TestCase):
    def test_reference_heights(self):
        self.assertEqual(reference_height(font()), 10)
        ext = ShxFont(bigfont([(b"A\x00", "A", [vec(1, 0), 0])], info=(15, 0, 2, 14, 0)))
        self.assertEqual(reference_height(ext), 15)  # extended big font: its height field
        gb = ShxFont(bigfont([(b"A\x00", "A", [vec(1, 0), 0])], info=(0, 64, 2, 0)))
        self.assertEqual(reference_height(gb), 8)    # as gbcbig in AutoCAD 2026
        self.assertEqual(gb.info.below, 64)           # its record reads as above 0, below 64


SPACE = (32, "space", [PEN_UP, vec(4, 0), 0])  # draws nothing, advances 4


class JustificationTests(unittest.TestCase):
    def setUp(self):
        self.font = font(SPACE)

    def assertPoint(self, got, want):
        self.assertAlmostEqual(got[0], want[0], places=9)
        self.assertAlmostEqual(got[1], want[1], places=9)

    def test_box_counts_the_cells_of_blank_glyphs(self):
        m = measure_text(TextStyle(self.font), " A ")  # space 0..0.4, A 0.4..1.4 (ink), space 1.6..2.0
        box = m.justification_box()
        self.assertAlmostEqual(box.min_x, 0.0)
        self.assertAlmostEqual(box.max_x, 2.0)

    def test_offsets(self):
        m = measure_text(TextStyle(self.font, height=2), "A")  # ink 0..2 x 0..2; below 2/10
        self.assertPoint(m.alignment_offset("center", "baseline"), (1, 0))
        self.assertPoint(m.alignment_offset("right", "top"), (2, 2))
        self.assertPoint(m.alignment_offset("left", "bottom"), (0, -0.4))
        self.assertPoint(m.alignment_offset("center", "middle"), (1, 1))
        self.assertPoint(m.alignment_offset("middle", "baseline"), (1, 1))  # the middle of the box

    def test_mirroring_reverses_the_offset(self):
        m = measure_text(TextStyle(self.font, height=2, backward=True, upside_down=True), "A")
        self.assertPoint(m.alignment_offset("right", "top"), (-2, -2))

    def test_insertion_point_is_rotated(self):
        m = measure_text(TextStyle(self.font, height=2), "A")
        self.assertPoint(m.insertion_point((10, 10), "right", "baseline", 90), (10, 8))

    def test_bottom_uses_the_big_font_descent(self):
        big = ShxFont(bigfont([(b"\xa0\x82", "a", [vec(1, 0), 0])], info=(20, 5, 0, 0)))
        m = measure_text(TextStyle(self.font, big, height=2), "A")
        self.assertPoint(m.alignment_offset("left", "bottom"), (0, -0.5))  # 5/20 of 2, not 2/10

    def test_fit_and_aligned(self):
        style = TextStyle(self.font, height=1, width_factor=0.5)
        fitted, rotation = fit_text(style, "A", (0, 0), (0, 3), "fit")
        self.assertAlmostEqual(fitted.width_factor, 3.0)  # "A" is 1 wide at width factor 1
        self.assertAlmostEqual(rotation, 90.0)
        aligned, _ = fit_text(style, "A", (0, 0), (3, 0), "aligned")
        self.assertAlmostEqual(aligned.height, 6.0)       # 0.5 wide at height 1 with width factor 0.5
        self.assertAlmostEqual(aligned.width_factor, 0.5)
        _, back = fit_text(replace(style, backward=True), "A", (0, 0), (3, 0), "fit")
        self.assertAlmostEqual(back, 180.0)               # backward text runs the other way
        _, down = fit_text(style, "A", (0, 0), (-3, -3), "fit")
        self.assertAlmostEqual(down, 225.0)               # in [0, 360), as AutoCAD stores rotations

    def test_unknown_justification(self):
        with self.assertRaises(ValueError):
            measure_text(TextStyle(self.font), "A").alignment_offset("centre")


class BigFontSingleByteTests(unittest.TestCase):
    def test_unifont_style_takes_ascii_the_big_font_has_from_it(self):
        main = ShxFont(unifont([A, Q, SPACE]))
        big = ShxFont(bigfont([(b" \x00", "space", [PEN_UP, vec(2, 0), 0])], info=(20, 0, 0, 0)))
        (f, code), = encode_text(" ", TextStyle(main, big))
        self.assertIs(f, big)
        self.assertEqual(code, 0x20)
        self.assertEqual(encode_text("Ä", TextStyle(main, big))[0], (main, 0xC4))  # >= 0x80: main font

    def test_shapes_style_takes_a_missing_code_from_the_big_font(self):
        big = ShxFont(bigfont([(b"\xc0\x00", "A grave", [vec(1, 0), 0])], info=(20, 0, 0, 0)))
        style = TextStyle(font(SPACE), big)
        self.assertEqual(encode_text("À", style), [(big, 0xC0)])       # the shapes font lacks 0xC0
        self.assertEqual(encode_text(" ", style), [(style.font, 0x20)])  # the shapes font has its space

    def test_only_single_byte_codes_of_a_double_byte_code_page_come_from_the_big_font(self):
        big = ShxFont(bigfont([(b"\xfe\x00", "thorn", [vec(1, 0), 0])], info=(20, 0, 0, 0)))
        style = TextStyle(font(SPACE), big)
        self.assertEqual(encode_text("þ", style), [(style.font, 0xFE)])  # 0xFE: not taken; drawn as "?"
        self.assertEqual([c for _, c in measure_text(style, "þ").missing], [0xFE])

    def test_count_zero_arcs_follow_the_style_main_font(self):
        # a big-font glyph with an octant arc of count 0: a circle in a unifont style, nothing in a shapes style
        circle = [PEN_DOWN, 10, 4, 0x00, 0]  # octant arc, radius 4, start 0, count 0
        big = ShxFont(bigfont([(b"\xa1\x00", "ring", circle)], info=(10, 2, 0, 0)))
        uni_style = TextStyle(ShxFont(unifont([A, Q, (0xA1, "x", [0])])), big)
        shapes_style = TextStyle(font(), big)
        self.assertAlmostEqual(measure_text(shapes_style, "¡").extents().width, 0.0)  # only the pen-down point
        g = big.lookup(0xA1)
        from shxtoolkit.glyph import outline  # pylint: disable=import-outside-toplevel
        self.assertAlmostEqual(outline(big, g, uni_style.font).extents().width, 8.0)  # full circle
        self.assertAlmostEqual(outline(big, g, shapes_style.font).extents().width, 0.0)


class ShapesCharacterTests(unittest.TestCase):
    def test_version_1_0_symbols_try_the_dos_codes_before_127_to_129(self):
        glyphs = [(0xED, "phi", [vec(2, 4), 0]), (129, "old dia", [vec(1, 0), 0])]
        v10 = font(*glyphs)
        v11 = font(*glyphs, version="1.1")
        self.assertEqual([c for _, c in encode_text("%%c", TextStyle(v10))], [0xED])
        self.assertEqual([c for _, c in encode_text("∅", TextStyle(v10))], [0xED])
        self.assertEqual([c for _, c in encode_text("%%c", TextStyle(v11))], [0x3F])  # 1.1: only 258

    def test_a_missing_code_is_looked_up_in_the_other_windows_code_pages(self):
        greek = font((0xE1, "alpha", [vec(1, 0), 0]))       # alpha in code page 1253
        baltic = font((0xA8, "O slash", [vec(1, 0), 0]))    # O-slash in code page 1257
        self.assertEqual([c for _, c in encode_text("α", TextStyle(greek))], [0xE1])
        self.assertEqual([c for _, c in encode_text("Ø", TextStyle(baltic))], [0xA8])  # 1252's 0xD8 is missing
        self.assertEqual([c for _, c in encode_text("Ж", TextStyle(greek))], [0x3F])   # nowhere: "?"

    def test_c1_controls_are_their_own_bytes(self):
        # U+0080 is the byte 0x80, although code page 1252 has the euro sign there
        f = font((0x80, "C cedilla", [vec(1, 0), 0]), (0x81, "u umlaut", [vec(1, 0), 0]))
        self.assertEqual([c for _, c in encode_text("\x80\x81€", TextStyle(f))], [0x80, 0x81, 0x80])

    def test_windows_stand_ins_for_undefined_bytes_are_found(self):
        # Windows gives bytes a code page leaves undefined private-use stand-ins: U+F8C4 is 874's 0xDE and U+F8FC
        # 1257's 0xA1. U+05BA (a Hebrew point) is 1255's 0xCA.
        f = font((0xDE, "a", [vec(1, 0), 0]), (0xA1, "b", [vec(1, 0), 0]), (0xCA, "c", [vec(1, 0), 0]))
        self.assertEqual([c for _, c in encode_text("\uf8c4\uf8fc\u05ba", TextStyle(f))], [0xDE, 0xA1, 0xCA])


WIDE_SPACE = (32, "space", [PEN_UP, vec(10, 0), 0])  # draws nothing, advance 10


class LineTests(BoxAssertions):
    """%%u, %%o and %%k: lines through the pen positions, 0.15 text heights to the left (A: 1 wide, advance 1.2)."""

    def setUp(self):
        self.shapes = font(WIDE_SPACE)
        self.uni = ShxFont(unifont([A, Q, WIDE_SPACE], info=(10, 2, 0, 0, 0, 0)))

    def test_underline_runs_through_the_pen_positions(self):
        m = measure_text(TextStyle(self.shapes), "%%uAA")
        kind, points = m.decorations[0]
        self.assertEqual(kind, "u")
        for got, want in zip(points, [(-0.15, -0.2), (1.05, -0.2), (2.25, -0.2)]):
            self.assertBox(got, want)
        self.assertBox(m.extents(), (-0.15, -0.2, 2.25, 1.0))

    def test_overline_and_strike_through_heights_and_runs(self):
        m = measure_text(TextStyle(self.shapes, height=2.0), "%%oA%%o%%kA")
        (k1, strike), (k2, over) = sorted(m.decorations)
        self.assertEqual((k1, k2), ("k", "o"))
        self.assertBox(over[0] + over[-1], (-0.3, 2.4, 2.1, 2.4))      # over the first A, 1.2 heights up
        self.assertBox(strike[0] + strike[-1], (2.1, 1.0, 4.5, 1.0))   # over the second, half a height up

    def test_lines_left_on_are_listed_underline_overline_strike_through(self):
        m = measure_text(TextStyle(self.shapes), "%%k%%o%%uA")
        self.assertEqual([kind for kind, _ in m.decorations], ["u", "o", "k"])

    def test_a_line_over_nothing_is_a_point(self):
        self.assertBox(measure_text(TextStyle(self.shapes), "%%u").extents(), (-0.15, -0.2, -0.15, -0.2))

    def test_spaces_count_with_their_cells_under_a_line_in_unifonts_only(self):
        self.assertBox(measure_text(TextStyle(self.uni), "%%uA ").extents(), (-0.15, -0.2, 2.2, 1.0))
        self.assertBox(measure_text(TextStyle(self.shapes), "%%uA ").extents(), (-0.15, -0.2, 2.05, 1.0))
        self.assertBox(measure_text(TextStyle(self.uni), "A ").extents(), (0, 0, 1, 1))  # without a line: ink only

    def test_the_width_factor_scales_the_whole_line(self):
        m = measure_text(TextStyle(self.shapes, width_factor=0.5), "%%uA")
        self.assertBox(m.extents(), (-0.075, -0.2, 0.525, 1.0))

    def test_lines_count_in_the_justification_box(self):
        m = measure_text(TextStyle(self.shapes), "%%uA")  # ink 0..1 x 0..1, line -0.15..1.05 at -0.2
        self.assertBox(m.justification_box(), (-0.15, -0.2, 1.05, 1.0))
        self.assertBox(m.alignment_offset("center", "baseline"), (0.45, 0.0))
        self.assertBox(m.alignment_offset("right", "baseline"), (1.05, 0.0))
        self.assertBox(m.alignment_offset("middle"), (0.45, 0.4))
        self.assertBox(measure_text(TextStyle(self.shapes), "%%u").alignment_offset("middle"), (-0.15, -0.2))
        fitted, _ = fit_text(TextStyle(self.shapes), "%%oAA", (0, 0), (12, 0))  # the overline ends at 2.25, the ink at 2.2
        self.assertAlmostEqual(fitted.width_factor, 12 / 2.25, places=9)
        aligned, _ = fit_text(TextStyle(self.shapes), "%%u", (0, 0), (12, 0), "aligned")  # the box ends at -0.15
        self.assertAlmostEqual(aligned.height, 80.0, places=9)

    def test_a_line_over_no_character_counts_in_the_box_but_is_not_drawn(self):
        with_line, plain = measure_text(TextStyle(self.shapes), "A%%u"), measure_text(TextStyle(self.shapes), "A")
        self.assertBox(with_line.extents(), (0, -0.2, 1.05, 1.0))  # the point at the end: (1.2 - 0.15, -0.2)
        self.assertBox(with_line.ink_box(), plain.ink_box())
        self.assertEqual(len(with_line.lines()), len(plain.lines()))

    def test_lines_are_drawn_and_in_the_ink(self):
        m = measure_text(TextStyle(self.shapes), "%%uA")
        self.assertIn([(-0.15, -0.2), (1.05, -0.2)], [[tuple(round(v, 9) for v in p) for p in line] for line in m.lines()])
        self.assertBox(m.ink_box(), (-0.15, -0.2, 1.05, 1.0))


class UnconvertedCharacterTests(BoxAssertions):
    """A character the style has no code for is drawn as "?" and listed in `missing` by its own code."""

    def test_not_in_the_code_page(self):
        style = TextStyle(font())
        m = measure_text(style, chr(0x4E2D))
        self.assertEqual(m.missing, ((style.font, 0x4E2D),))
        self.assertEqual([g.code for g in m.glyphs], [0x3F])

    def test_beyond_u_ffff_in_a_unifont(self):
        style = TextStyle(ShxFont(unifont([A, Q])))
        self.assertEqual(measure_text(style, chr(0x1F600)).missing, ((style.font, 0x1F600),))

    def test_user_defined_and_unknown_m_codes(self):
        style = TextStyle(font(), code_page=932)
        self.assertEqual(measure_text(style, "\\M+1F040").missing, ((style.font, 0xE000),))  # a user-defined character
        self.assertEqual(measure_text(style, "\\M+1A082").missing, ((style.font, 0xA082),))  # no character, no big font

    def test_listed_once_when_the_font_has_no_question_mark(self):
        style = TextStyle(ShxFont(shapes_font([A], info=INFO)))
        m = measure_text(style, chr(0x4E2D))
        self.assertEqual((m.missing, m.glyphs), (((style.font, 0x4E2D),), ()))

    def test_codes_from_encode_text_keep_it(self):
        style = TextStyle(font())
        self.assertEqual(measure_codes(style, encode_text(chr(0x4E2D), style)).missing, ((style.font, 0x4E2D),))
        self.assertEqual(encode_text(chr(0x4E2D), style), [(style.font, 0x3F)])


if __name__ == "__main__":
    unittest.main()
