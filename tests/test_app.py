# Copyright (c) 2026 Tibor Váncza
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was
# not distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""The test app (shxtoolkit.app): its model without Tk, and a smoke test of the window when Tk is available."""
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from shxtoolkit import Box, ShxFont, TextStyle, measure_text
from shxtoolkit.app.model import (default_font, fit_transform, glyph_report, list_fonts, load_font, padded,
                                  parse_code, shown_code, text_report)

from .helpers import PEN_DOWN, PEN_UP, bigfont, shapes_font, unifont, vec

SQUARE = [PEN_DOWN, vec(10, 0), vec(10, 4), vec(10, 8), vec(10, 12), PEN_UP, vec(12, 0), 0]


class TempFonts(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)  # runs even when a test skips in setUp
        self.folder = Path(temp.name)
        (self.folder / "main.shx").write_bytes(unifont([(0x41, "A", SQUARE), (0x3F, "Q", [vec(4, 0), 0])],
                                                       info=(10, 2, 0, 0, 0, 0)))
        (self.folder / "big.shx").write_bytes(bigfont([(b"\xa0\x82", "a", SQUARE)]))
        (self.folder / "notes.shx").write_bytes(b"not a font")


class ModelTests(TempFonts):
    def test_load_font_builds_every_glyph(self):
        loaded = load_font(self.folder / "main.shx")
        self.assertEqual([r.shown for r in loaded.rows], ["U+0041", "U+003F"])
        self.assertEqual(loaded.rows[0].extents, Box(0, 0, 10, 10))
        self.assertEqual((loaded.rows[0].char, loaded.rows[0].advance), ("A", 12))

    def test_list_fonts_skips_files_that_are_not_shx(self):
        self.assertEqual([(p.name, k) for p, k in list_fonts(self.folder)], [("big.shx", "bigfont"),
                                                                             ("main.shx", "unifont")])

    def test_parse_code(self):
        uni = ShxFont.load(self.folder / "main.shx")
        self.assertEqual([parse_code(t, uni) for t in ("U+0041", "0x41", "65", "A", "", "xyz")],
                         [65, 65, 65, 65, None, None])
        big = ShxFont.load(self.folder / "big.shx")
        self.assertEqual(parse_code("0x82A0", big), 0xA082)  # as shown -> internal
        self.assertEqual(shown_code(big, 0xA082), "0x82A0")
        self.assertEqual([parse_code(t, uni) for t in ("U+1F600", "070000", "²")], [None, None, 0xB2])  # ² is a character

    def test_fit_transform_centres_the_box(self):
        scale, tx, ty = fit_transform(Box(0, 0, 10, 10), 200, 100, margin=0)
        sx0, sy0 = 0 * scale + tx, ty - 0 * scale
        sx1, sy1 = 10 * scale + tx, ty - 10 * scale
        self.assertAlmostEqual((sx0 + sx1) / 2, 100)
        self.assertAlmostEqual((sy0 + sy1) / 2, 50)
        self.assertGreater(sy0, sy1)  # y points up on screen

    def test_default_font_falls_back_to_an_installed_autocad(self):
        program_files = self.folder / "pf"
        for product in ("AutoCAD 2025", "AutoCAD 2026"):
            (program_files / "Autodesk" / product / "Fonts").mkdir(parents=True)
            (program_files / "Autodesk" / product / "Fonts" / "txt.shx").write_bytes(b"x")
        newest = program_files / "Autodesk" / "AutoCAD 2026" / "Fonts" / "txt.shx"
        self.assertEqual(default_font([str(program_files)]), newest)
        self.assertIsNone(default_font([str(self.folder / "no-program-files")]))

    def test_the_newest_release_comes_first(self):  # by its year, not by the folder name
        program_files = self.folder / "pf"
        for product in ("AutoCAD LT 2022", "AutoCAD Map 3D 2020", "AutoCAD 2026", "AutoCAD LT 2026"):
            (program_files / "Autodesk" / product / "Fonts").mkdir(parents=True)
            (program_files / "Autodesk" / product / "Fonts" / "txt.shx").write_bytes(b"x")
        self.assertEqual(default_font([str(program_files)]),
                         program_files / "Autodesk" / "AutoCAD 2026" / "Fonts" / "txt.shx")

    def test_a_code_twice_in_a_font_shows_each_record(self):
        path = self.folder / "twice.shx"
        path.write_bytes(shapes_font([(0x41, "A1", [PEN_DOWN, vec(10, 0), 0]), (0x41, "A2", [PEN_DOWN, vec(4, 0), 0])]))
        loaded = load_font(path)
        self.assertEqual([r.name for r in loaded.rows], ["A1", "A2"])
        self.assertIn("name 'A2'", glyph_report(loaded.font, loaded.rows[1].glyph))
        self.assertIn("x 0 .. 4", glyph_report(loaded.font, loaded.rows[1].glyph))

    def test_digits_are_a_code(self):
        uni = ShxFont.load(self.folder / "main.shx")
        self.assertEqual((parse_code("7", uni), parse_code("U+0037", uni)), (7, 0x37))

    def test_padded_never_returns_an_empty_box(self):
        self.assertGreater(padded(Box(3, 3, 3, 3)).width, 0)
        self.assertGreater(padded(Box(0, 0, 0, 5)).width, 0)

    def test_reports(self):
        font = ShxFont.load(self.folder / "main.shx")
        self.assertIn("AutoCAD box : x 0 .. 10, y 0 .. 10", glyph_report(font, 0x41))
        self.assertIn("not in this font", glyph_report(font, 0x42))
        m = measure_text(TextStyle(font), "AZ")
        report = text_report(m)
        self.assertIn("missing     : U+005A Z", report)
        self.assertIn("advance     : 1.6", report)
        big = ShxFont.load(self.folder / "big.shx")
        m = measure_text(TextStyle(font, big), "\\M+1A082")  # raw big-font code the big font lacks
        self.assertIn("missing     : 0xA082", text_report(m))  # shown as the big font shows it


class WindowSmokeTests(TempFonts):
    def setUp(self):
        super().setUp()
        try:
            import tkinter  # pylint: disable=import-outside-toplevel
            from shxtoolkit.app.window import App  # pylint: disable=import-outside-toplevel
        except ImportError as e:
            self.skipTest(f"Tk not available: {e}")
        try:
            self.app = App()
        except tkinter.TclError as e:  # no display
            self.skipTest(f"Tk cannot open a window: {e}")
        self.addCleanup(self.app.destroy)
        self.app.withdraw()

    def test_show_a_font_select_glyphs_and_measure_text(self):
        app = self.app
        app.fonts = list_fonts(self.folder)
        app.show_loaded(load_font(self.folder / "main.shx"))
        app.update()
        self.assertEqual(len(app.tree.get_children()), 2)
        self.assertIn("U+0041", app.glyph_view.details.get("1.0", "end"))
        app.go_to("U+003F")
        app.update()
        self.assertEqual(app.tree.selection(), ("1",))
        self.assertIn("U+003F", app.glyph_view.details.get("1.0", "end"))
        self.assertTrue(app.glyph_view.canvas.find_all())  # something was drawn
        app.text_view.text.set("AA")
        app.text_view.update_now()
        self.assertIn("advance     : 2.4", app.text_view.report.get("1.0", "end"))
        self.assertTrue(app.text_view.canvas.find_all())

    def test_a_failed_open_leaves_the_window_as_it_was(self):
        app = self.app
        app.show_loaded(load_font(self.folder / "main.shx"))
        other = self.folder / "other"
        other.mkdir()
        (other / "bad.shx").write_bytes(b"not a font")
        with mock.patch("shxtoolkit.app.window.messagebox.showerror") as error:
            app.open(other / "bad.shx")
            deadline = time.monotonic() + 10
            while not error.called and time.monotonic() < deadline:
                app.update()
                time.sleep(0.02)
        self.assertTrue(error.called)
        self.assertEqual((app.folder, app.font_choice.get(), app.loaded.path.name), (self.folder, "main.shx", "main.shx"))

    def test_bad_numbers_clear_the_text_tab(self):
        app = self.app
        app.show_loaded(load_font(self.folder / "main.shx"))
        for field, value, message in ((app.text_view.height, "nan", "finite"), (app.text_view.oblique, "86", "-85")):
            field.set(value)
            app.text_view.update_now()
            self.assertIsNone(app.text_view.measure)
            self.assertIn(message, app.text_view.report.get("1.0", "end"))
            self.assertFalse(app.text_view.canvas.find_all())
            field.set("1" if field is app.text_view.height else "0")

    def test_a_big_font_is_not_used_as_the_styles_font(self):
        app = self.app
        app.show_loaded(load_font(self.folder / "big.shx"))
        self.assertIsNone(app.text_view.main)
        self.assertIn("is a big font", app.text_view.fonts_label.cget("text"))


if __name__ == "__main__":
    unittest.main()
