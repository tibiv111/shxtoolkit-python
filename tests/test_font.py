# Copyright (c) 2026 Tibor Váncza
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was
# not distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""Reading SHX files."""
import unittest

from shxtoolkit import BIGFONT, SHAPES, UNIFONT, ShxFont, ShxFormatError, detect_kind
from shxtoolkit.font import DEFAULT_REFERENCE_SIZE

from .helpers import PEN_DOWN, bigfont, shapes_font, unifont, vec

SQUARE = [PEN_DOWN, vec(10, 0), vec(10, 4), vec(10, 8), vec(10, 12), 0]


class DetectionTests(unittest.TestCase):
    def test_kinds(self):
        self.assertEqual(detect_kind(shapes_font([(65, "A", SQUARE)])), SHAPES)
        self.assertEqual(detect_kind(unifont([(65, "A", SQUARE)])), UNIFONT)
        self.assertEqual(detect_kind(bigfont([(b"A\x00", "A", SQUARE)])), BIGFONT)

    def test_signature_ignores_case_and_version(self):  # compared without case; the version text is not checked
        self.assertEqual(detect_kind(b"autocad-86 SHAPES 9.9\r\n\x1a" + b"\x00" * 8), SHAPES)

    def test_version_text(self):  # AutoCAD's symbol fallback depends on it
        self.assertEqual(ShxFont(shapes_font([(65, "A", SQUARE)], version="1.1")).version, "1.1")
        self.assertEqual(ShxFont(unifont([(65, "A", SQUARE)])).version, "1.0")

    def test_rejects_other_files(self):
        self.assertIsNone(detect_kind(b"AutoCAD-87 shapes 1.0"))
        self.assertIsNone(detect_kind(b"AutoCAD-86 fonts"))
        with self.assertRaises(ShxFormatError):
            ShxFont(b"hello")


class ShapesTests(unittest.TestCase):
    def test_layout_and_lookup(self):
        font = ShxFont(shapes_font([(65, "A", SQUARE), (66, "B", [vec(5, 0), 0])], version="1.1"))
        self.assertEqual(font.declared_count, 3)
        self.assertEqual([g.code for g in font.glyphs()], [65, 66])  # code 0 is not listed
        a = font.lookup(65)
        self.assertEqual((a.name, a.spec), ("A", bytes(SQUARE)))
        self.assertIsNone(font.lookup(67))

    def test_first_match_wins(self):
        font = ShxFont(shapes_font([(65, "first", [vec(1, 0), 0]), (65, "second", [vec(2, 0), 0])]))
        self.assertEqual(font.lookup(65).name, "first")
        self.assertEqual([g.name for g in font.glyphs()], ["first", "second"])  # the list shows both

    def test_viewer_count(self):
        self.assertEqual(ShxFont(shapes_font([(65, "A", SQUARE)])).viewer_count, 1)       # N - 1
        self.assertEqual(ShxFont(shapes_font([(65, "A", SQUARE)], info=None)).viewer_count, 1)  # no code 0

    def test_font_info_only_when_first_number_is_zero(self):
        font = ShxFont(shapes_font([(130, "dash", [vec(4, 0), 0])], info=None))
        self.assertFalse(font.info.present)
        self.assertEqual((font.info.width_ref, font.info.height_ref), (DEFAULT_REFERENCE_SIZE,) * 2)
        self.assertEqual(font.problems, [])

    def test_font_info_values(self):
        font = ShxFont(shapes_font([(65, "A", SQUARE)], info=(18, 6, 2, 0), name="ISO-like"))
        info = font.info
        self.assertEqual((info.name, info.above, info.below, info.modes), ("ISO-like", 18, 6, 2))
        self.assertEqual((info.width_ref, info.height_ref), (18.0, 18.0))

    def test_missing_font_info_is_reported(self):  # SHX Viewer cannot open such a file
        data = shapes_font([(65, "A", SQUARE)], info=None, first=0)
        font = ShxFont(data)
        self.assertTrue(any("font-information" in p for p in font.problems))
        self.assertFalse(font.info.present)


class TruncatedTests(unittest.TestCase):
    def test_a_shapes_index_longer_than_the_file_is_reported_once(self):
        data = bytearray(shapes_font([(65, "A", SQUARE)]))
        data[0x1C:0x1E] = (0x7FFF).to_bytes(2, "little")  # declared count
        font = ShxFont(bytes(data))
        self.assertIn("shapes: index ends before the declared count", font.problems)
        self.assertLess(len(font.problems), 10)


class UnifontTests(unittest.TestCase):
    def test_pseudo_record_and_count(self):
        data = unifont([(0x41, "A", SQUARE), (0x2205, "dia", [vec(3, 0), 0])], info=(6, 2, 2, 0, 0, 0), name="TXT")
        font = ShxFont(data)
        self.assertEqual(font.declared_count, 3)        # count includes the font-info record
        self.assertEqual(font.viewer_count, 2)
        self.assertEqual([g.code for g in font.glyphs()], [0x41, 0x2205])
        self.assertEqual((font.info.name, font.info.above, font.info.below), ("TXT", 6, 2))

    def test_more_than_32767_glyphs(self):  # the count is 32-bit; the viewer's count uses only 16 bits
        glyphs = [(0x100 + i, "", [vec(1, 0), 0]) for i in range(33000)]
        font = ShxFont(unifont(glyphs, info=(6, 2, 2, 0, 0, 0), name="BIG"))
        self.assertEqual(len(list(font.glyphs())), 33000)
        self.assertEqual(font.info.above, 6)
        self.assertIsNotNone(font.lookup(0x100 + 32999))


class BigFontTests(unittest.TestCase):
    def test_codes_are_byte_swapped_internally(self):
        font = ShxFont(bigfont([(b"\xbf\x85", "kanji", SQUARE), (b"A\x00", "A", SQUARE)]))
        self.assertEqual([g.code for g in font.glyphs()], [0xBF85, 0x41])
        self.assertEqual(font.display_code(0xBF85), 0x85BF)   # as the viewer prints it
        self.assertEqual(font.ranges, [(0x81, 0x9F)])

    def test_empty_slots_and_count(self):
        font = ShxFont(bigfont([(b"A\x00", "A", SQUARE)], empty_slots=3))
        self.assertEqual(font.declared_count, 5)
        self.assertEqual(font.viewer_count, 1)

    def test_entry_past_end_of_file_is_not_found(self):
        data = bytearray(bigfont([(b"A\x00", "A", SQUARE)]))
        # make entry 1 (the glyph) point past the end of the file
        index = 0x1F + 4 * 1 + 8
        data[index + 4:index + 8] = (len(data) + 100).to_bytes(4, "little")
        font = ShxFont(bytes(data))
        self.assertIsNone(font.lookup(0x41))
        self.assertEqual(font.viewer_count, 0)
        self.assertIn("big font glyph 65: record lies outside the file", font.problems)

    def test_a_range_table_longer_than_the_file_is_read_as_far_as_it_goes(self):
        data = bytearray(bigfont([(b"A\x00", "A", SQUARE)]))
        data[0x1D:0x1F] = (0x7FFF).to_bytes(2, "little")  # range count
        font = ShxFont(bytes(data[:0x40]))
        self.assertLess(len(font.ranges), 10)
        self.assertIn("big font: range table ends before the declared count", font.problems)

    def test_extended_font_info(self):  # 5 bytes: height, 0, modes, width, 0
        font = ShxFont(bigfont([(b"A\x00", "A", SQUARE)], info=(15, 0, 2, 14, 0)))
        self.assertEqual((font.info.height_ref, font.info.width_ref, font.info.modes), (15.0, 14.0, 2))
        self.assertEqual((font.info.above, font.info.extended), (0, True))

    def test_font_info_first_byte_zero(self):  # e.g. gbcbig.shx: 0, 64, 2, 0
        font = ShxFont(bigfont([(b"A\x00", "A", SQUARE)], info=(0, 64, 2, 0)))
        self.assertEqual((font.info.width_ref, font.info.height_ref, font.info.above), (64.0, 64.0, 0))


if __name__ == "__main__":
    unittest.main()
