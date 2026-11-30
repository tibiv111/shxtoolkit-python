# Copyright (c) 2026 Tibor Váncza
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was
# not distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""SHX Viewer 1.1's rules: glyph geometry, font box, text layout and pixel output, giving the same
results as the viewer. Kept for verification and for the test app; the main package follows AutoCAD's
rules instead.
"""
from .geometry import GlyphGeometry, build_glyph, font_box, glyph_geometry
from .pixels import (DETAIL_CLIENT, DETAIL_INSET, ICON_CELL, ZOOM_MAX, ZOOM_MIN, GlyphPixels, PixelPoint,
                     TextPixels, detail_cell, glyph_pixels, text_pixels)
from .text import PlacedGlyph, TextLayout, layout_text, tokenize

__all__ = [
    "GlyphGeometry", "build_glyph", "glyph_geometry", "font_box",
    "PlacedGlyph", "TextLayout", "layout_text", "tokenize",
    "PixelPoint", "GlyphPixels", "TextPixels", "glyph_pixels", "text_pixels", "detail_cell",
    "DETAIL_CLIENT", "DETAIL_INSET", "ICON_CELL", "ZOOM_MIN", "ZOOM_MAX",
]
