# Copyright (c) 2026 Tibor Váncza
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was
# not distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""The viewer's text tokenizing and measuring."""
import unittest

from shxtoolkit import BIGFONT, SHAPES, UNIFONT, ShxFont
from shxtoolkit.viewer import layout_text, tokenize

from .helpers import PEN_DOWN, PEN_UP, shapes_font, vec


class TokenizerTests(unittest.TestCase):
    def test_plain_and_special_codes(self):
        self.assertEqual(tokenize("A%%d%%P%%c", SHAPES), [0x41, 0x100, 0x101, 0x102])
        self.assertEqual(tokenize("%%D%%p%%C", UNIFONT), [0xB0, 0xB1, 0x2205])

    def test_percent_forms(self):
        self.assertEqual(tokenize("%%065%%%", SHAPES), [65, 0x25])
        self.assertEqual(tokenize("%%x", SHAPES), [0x25, 0x25, 0x78])   # malformed: taken literally
        self.assertEqual(tokenize("%%12", SHAPES), [0x25, 0x25, 0x31, 0x32])  # needs exactly 3 digits

    def test_unicode_escape(self):
        self.assertEqual(tokenize("\\U+00B0\\u+2205", UNIFONT), [0xB0, 0x2205])
        self.assertEqual(tokenize("\\U+00G0", UNIFONT)[0], 0x5C)  # bad hex digit: literal '\'

    def test_bigfont_pairs_every_two_bytes(self):
        self.assertEqual(tokenize(b"\x85\xbf", BIGFONT), [0xBF85])   # lead | trail << 8
        self.assertEqual(tokenize("AB", BIGFONT), [0x4241])          # ASCII is paired too
        self.assertEqual(tokenize("ABC", BIGFONT), [0x4241, 0x43])
        self.assertEqual(tokenize("%A", BIGFONT), [0x4125])           # a lone '%' is paired
        self.assertEqual(tokenize("%%x", BIGFONT), [0x25, 0x7825])    # malformed '%%' is not

    def test_stops_at_nul(self):
        self.assertEqual(tokenize(b"AB\x00C", SHAPES), [0x41, 0x42])


class LayoutTests(unittest.TestCase):
    def setUp(self):
        # A draws 4 units and moves the pen to 6; B draws a 10x10 square and ends at 0
        self.font = ShxFont(shapes_font([
            (65, "A", [PEN_DOWN, vec(4, 0), PEN_UP, vec(2, 0), 0]),
            (66, "B", [PEN_DOWN, vec(10, 0), vec(10, 4), vec(10, 8), vec(10, 12), 0]),
        ]))

    def test_width_is_the_sum_of_advances(self):
        layout = layout_text(self.font, "AAB")
        self.assertEqual(layout.width, 12)
        self.assertEqual([g.x for g in layout.glyphs], [0, 6, 12])
        self.assertEqual(layout.height, 10)  # font box height

    def test_width_factor_and_missing_codes(self):
        layout = layout_text(self.font, "AZA", width_factor=0.5)
        self.assertEqual(layout.width, 6)
        self.assertEqual(layout.missing, [0x5A])


if __name__ == "__main__":
    unittest.main()
