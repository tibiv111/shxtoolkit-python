# Copyright (c) 2026 Tibor Váncza
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was
# not distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""shxtoolkit: read AutoCAD .shx fonts and measure glyphs and text the way AutoCAD 2026 does.

    from shxtoolkit import ShxFont, TextStyle, measure_text, glyph_outline

    font = ShxFont.load("txt.shx")
    m = measure_text(TextStyle(font, height=2.5), "ABC")
    print(m.extents(), m.ink_box(), m.advance)

The README summarises AutoCAD's measuring rules. SHX Viewer 1.1's own rules (for verification) are in
shxtoolkit.viewer.
"""
from .codepage import SUPPORTED as CODE_PAGES
from .font import BIGFONT, SHAPES, UNIFONT, FontInfo, Glyph, ShxFont, ShxFormatError, detect_kind
from .glyph import GlyphOutline, glyph_outline
from .interpreter import Arc, Box, Dot, Line
from .text import (HORIZONTAL, VERTICAL, PlacedGlyph, TextMeasure, TextStyle, encode_text, fit_text, measure_codes,
                   measure_text, reference_height)

__version__ = "1.0.0"

__all__ = [
    "SHAPES", "UNIFONT", "BIGFONT", "ShxFont", "ShxFormatError", "Glyph", "FontInfo", "detect_kind",
    "Box", "Line", "Arc", "Dot", "GlyphOutline", "glyph_outline",
    "TextStyle", "TextMeasure", "PlacedGlyph", "measure_text", "measure_codes", "encode_text", "fit_text",
    "HORIZONTAL", "VERTICAL", "CODE_PAGES",
    "reference_height",
]
