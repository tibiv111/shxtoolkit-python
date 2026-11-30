# Copyright (c) 2026 Tibor Váncza
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was
# not distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""Windows code pages: names, and conversions that are the same on every platform.

Characters outside ASCII are written with chr() so the file stays plain ASCII.
"""
import struct
import unittest

from shxtoolkit import CODE_PAGES, ShxFont, TextStyle, codepage, encode_text

from .helpers import PEN_DOWN, SUB, bigfont, unifont, vec

A = (65, "A", [PEN_DOWN, vec(10, 0), 0])
Q = (63, "?", [PEN_DOWN, vec(4, 0), 0])


class CodePageNameTests(unittest.TestCase):
    def test_numbers_and_names(self):
        for value in (932, "932", "cp932", "CP932", "ANSI_932", " ansi_932 "):
            self.assertEqual(codepage.code_page_number(value), 932)
        self.assertEqual(codepage.code_page_number("windows-1252"), 1252)
        self.assertEqual(TextStyle(ShxFont(unifont([A, Q])), code_page="ANSI_1250").code_page, 1250)

    def test_other_code_pages_are_refused(self):
        for value in (437, 65001, "utf-8", "cp", "", True, chr(0xFF11) + "252"):  # a fullwidth digit
            with self.assertRaises(ValueError, msg=repr(value)):
                codepage.code_page_number(value)
        with self.assertRaises(ValueError):
            TextStyle(ShxFont(unifont([A, Q])), code_page=437)

    def test_the_fifteen_windows_ansi_code_pages(self):
        self.assertEqual(sorted(CODE_PAGES), [874, 932, 936, 949, 950, 1250, 1251, 1252, 1253, 1254, 1255, 1256,
                                              1257, 1258, 1361])
        self.assertEqual([codepage.get(n).number for n in CODE_PAGES], list(CODE_PAGES))  # every table loads


class WindowsTableTests(unittest.TestCase):
    """Facts of Windows' own tables, where converters elsewhere differ."""

    def test_double_byte_code_pages(self):
        cp932 = codepage.get(932)
        self.assertEqual(cp932.encode(chr(0x3042)), b"\x82\xa0")       # hiragana a
        self.assertEqual(cp932.decode_pair(0x87, 0x90), chr(0x2252))   # NEC row 13: approximately equal
        self.assertEqual(cp932.decode_pair(0xED, 0x40), chr(0x7E8A))   # NEC-selected IBM extension
        self.assertEqual(cp932.encode(chr(0x2170)), b"\xfa\x40")       # small roman one: the IBM code
        self.assertTrue(cp932.is_lead_byte(0x82))
        self.assertFalse(cp932.is_lead_byte(0x41))
        self.assertIsNone(cp932.decode_pair(0x41, 0x42))               # two characters, not one
        self.assertEqual(codepage.get(936).encode(chr(0x20AC)), b"\x80")      # euro
        self.assertEqual(codepage.get(1361).encode(chr(0xAC00)), b"\x88\x61")  # Johab: hangul ga
        for number, lead, trail in ((950, 0xFA, 0x40), (949, 0xC9, 0xA1), (936, 0xAA, 0xA1)):
            self.assertEqual(codepage.get(number).decode_pair(lead, trail), chr(0xE000))  # user-defined area

    def test_decoding_bytes(self):
        expected = "A" + chr(0x3042) + chr(0xFFFD)  # a lone lead byte at the end is no character
        self.assertEqual(codepage.get(932).decode(bytes([0x41, 0x82, 0xA0, 0x82])), expected)
        self.assertEqual(codepage.get(1252).decode(bytes([0x80])), chr(0x20AC))

    def test_a_damaged_table_is_a_value_error(self):
        with self.assertRaises(ValueError):
            codepage.CodePage(1252, b"junk")
        with self.assertRaises(ValueError):  # truncated after the header
            codepage.CodePage(1252, b"SHXCP1" + struct.pack("<HBB", 1252, 1, 0) + bytes(100))

    def test_single_byte_code_pages(self):
        self.assertEqual(codepage.get(1252).encode(chr(0x20AC)), b"\x80")
        self.assertEqual(codepage.get(1252).encode(chr(0x81)), b"\x81")      # an undefined byte's stand-in
        self.assertEqual(codepage.get(874).encode(chr(0xF8C4)), b"\xde")     # private-use stand-in
        self.assertEqual(codepage.get(1255).encode(chr(0x05BA)), b"\xca")    # Hebrew point holam haser for vav
        self.assertEqual(codepage.get(1252).encode(chr(0x0416)), b"")        # Cyrillic: not in 1252
        self.assertFalse(codepage.get(1252).double_byte)
        self.assertIsNone(codepage.get(1252).decode_pair(0x81, 0x40))


class MEscapeTests(unittest.TestCase):
    def setUp(self):
        self.main = ShxFont(unifont([A, Q], info=(10, 2, 0, 0, 0, 0)))
        self.big = ShxFont(bigfont([(b"\x90\x87", "raw", [SUB, 65, 0])], info=(20, 0, 2, 0),
                                   ranges=((0x81, 0x9F),)))

    def test_a_character_only_windows_decodes_is_a_character(self):
        # 932 0x8790 is a character in Windows' table, so the text holds it (the unifont's code), not the raw code
        self.assertEqual(encode_text("\\M+18790", TextStyle(self.main, self.big)), [(self.main, 0x2252)])


if __name__ == "__main__":
    unittest.main()
