# Copyright (c) 2026 Tibor Váncza
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was
# not distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""Console tool: glyph and text extents of an .shx file, the way AutoCAD 2026 measures them.

Examples:
    python -m shxtoolkit txt.shx
    python -m shxtoolkit txt.shx --glyph A --glyph 0x42 --points
    python -m shxtoolkit txt.shx --text "ABC" --height 2.5 --width-factor 0.8 --rotation 30
    python -m shxtoolkit txt.shx --bigfont bigfont.shx --code-page 932 --text "\\M+18A9F"
    python -m shxtoolkit txt.shx --viewer --glyph A     # SHX Viewer 1.1's numbers instead
"""
from __future__ import annotations

import argparse
import sys
from typing import List, Optional, Tuple

from .codepage import code_page_number
from .font import BIGFONT, ShxFont, ShxFormatError
from .glyph import glyph_outline, reference_height
from .interpreter import Box, Line
from .text import TextStyle, encode_text, measure_text


def _fmt(v: float) -> str:
    return f"{v:.6g}"


def _fmt_box(box: Optional[Box]) -> str:
    if box is None:
        return "none (draws nothing)"
    return (f"x {_fmt(box.min_x)} .. {_fmt(box.max_x)}, y {_fmt(box.min_y)} .. {_fmt(box.max_y)}"
            f"  (width {_fmt(box.width)}, height {_fmt(box.height)})")


def _codec(code_page: int) -> str:
    """The Python codec of a Windows code page, for the SHX Viewer rules (which use Python's codecs)."""
    return "johab" if code_page == 1361 else f"cp{code_page}"


def _number(text: str) -> Optional[int]:
    """U+0041, 0x41 or 65 (ASCII digits only) as a 16-bit code; None otherwise."""
    t = text.strip()
    try:
        if t[:2].upper() == "U+" or t[:2].lower() == "0x":
            value = int(t[2:], 16)
        elif t and all("0" <= c <= "9" for c in t):
            value = int(t)
        else:
            return None
    except ValueError:
        return None
    return value if 0 <= value <= 0xFFFF else None


def _glyph(text: str, style: TextStyle) -> Tuple[ShxFont, int]:
    """The font and code a --glyph argument names: a number in the main font, or one character
    encoded as in a text (it may go to the big font)."""
    value = _number(text)
    if value is not None:
        font = style.font
        if font.kind == BIGFONT and value > 0xFF:
            value = ((value & 0xFF) << 8) | (value >> 8)  # as shown -> internal
        return font, value
    if len(text) == 1:
        return encode_text(text, style)[0]
    raise ValueError(f"--glyph {text!r}: use U+0041, 0x41, 65 or a single character")


def main(argv: Optional[List[str]] = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="backslashreplace")  # e.g. CJK text on a cp1252 console
    parser = argparse.ArgumentParser(prog="shxtoolkit", description=__doc__.splitlines()[0])
    parser.add_argument("file", help=".shx file (the main font)")
    parser.add_argument("--bigfont", help="big font file, as in a text style")
    parser.add_argument("--glyph", action="append", default=[],
                        help="a glyph code in the main font (U+0041, 0x41, 65), or a single character, "
                             "encoded as in a text (it may go to the big font); repeatable. "
                             "Digits are codes: use U+0035 for the character 5")
    parser.add_argument("--points", action="store_true", help="with --glyph: list the drawn lines and arcs")
    parser.add_argument("--text", help="text to measure")
    parser.add_argument("--height", type=float, default=1.0)
    parser.add_argument("--width-factor", type=float, default=1.0)
    parser.add_argument("--oblique", type=float, default=0.0, help="oblique angle in degrees")
    parser.add_argument("--rotation", type=float, default=0.0, help="rotation in degrees")
    parser.add_argument("--backward", action="store_true")
    parser.add_argument("--upside-down", action="store_true")
    parser.add_argument("--code-page", default="1252",
                        help="the Windows code page AutoCAD runs with: 1252 (default), cp932, ANSI_932, ...")
    parser.add_argument("--viewer", action="store_true", help="print SHX Viewer 1.1's numbers instead")
    args = parser.parse_args(argv)
    try:
        args.code_page = code_page_number(args.code_page)
    except ValueError as e:
        parser.error(str(e))

    try:
        font = ShxFont.load(args.file)
        big = ShxFont.load(args.bigfont) if args.bigfont else None
    except (OSError, ShxFormatError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    try:
        return _viewer(font, args) if args.viewer else _autocad(font, big, args)
    except (ValueError, UnicodeEncodeError) as e:
        parser.error(str(e))  # exits with status 2, as for any other argument error
        raise  # not reached


def _autocad(font: ShxFont, big: Optional[ShxFont], args) -> int:
    info = font.info
    print(f"file:        {args.file}")
    print(f"type:        {font.kind} {font.version}")
    print(f"name:        {info.name or '(none)'}")
    print(f"glyphs:      {font.viewer_count}")
    print(f"font info:   above {info.above}, below {info.below}, modes {info.modes}; "
          f"one text height = {_fmt(reference_height(font))} font units")
    for p in font.problems:
        print(f"problem:     {p}")
    style = TextStyle(font, big, args.height, args.width_factor, args.oblique, args.backward,
                      args.upside_down, args.code_page)

    for text in args.glyph:
        owner, code = _glyph(text, style)
        g = glyph_outline(owner, code, font if owner is not font else None)
        which = "" if owner is font else " in the big font"
        print()
        if _number(text) is None and text != "?" and code == 0x3F and owner is font:
            print(f"glyph {text}: not a character of code page {args.code_page} (drawn as '?')")
            continue
        if g is None:
            print(f"glyph {text}: not in this font{which}")
            continue
        print(f"glyph {text} (code {code}, shown as {owner.display_code(code):X}){which}, font units:")
        print(f"  extents:   {_fmt_box(g.extents())}   (AutoCAD's box)")
        print(f"  ink:       {_fmt_box(g.ink_box())}")
        print(f"  end:       ({_fmt(g.end[0])}, {_fmt(g.end[1])})   (where the next glyph starts)")
        for p in g.problems:
            print(f"  problem:   {p}")
        if args.points:
            for s in g.segments:
                if isinstance(s, Line):
                    print(f"    line ({_fmt(s.x0)}, {_fmt(s.y0)}) -> ({_fmt(s.x1)}, {_fmt(s.y1)})")
                else:
                    print(f"    arc  centre ({_fmt(s.cx)}, {_fmt(s.cy)}) r {_fmt(s.r)}"
                          f"{' clockwise' if s.clockwise else ''}")
            for d in g.dots:
                print(f"    dot  ({_fmt(d.x)}, {_fmt(d.y)})")

    if args.text is not None:
        m = measure_text(style, args.text)
        print()
        print(f"text {args.text!r}: height {_fmt(args.height)}, width factor {_fmt(args.width_factor)}, "
              f"oblique {_fmt(args.oblique)}, rotation {_fmt(args.rotation)}")
        print(f"  extents:   {_fmt_box(m.extents(args.rotation))}   (AutoCAD's GeometricExtents)")
        print(f"  ink:       {_fmt_box(m.ink_box(args.rotation))}")
        print(f"  line box:  {_fmt_box(m.line_box(args.rotation))}")
        print(f"  advance:   {_fmt(m.advance)}")
        if m.missing:
            codes = ", ".join(f"0x{f.display_code(c):X}" for f, c in m.missing)
            print(f"  missing:   {codes} (drawn as '?')")
    return 0


def _viewer(font: ShxFont, args) -> int:
    from .viewer import font_box, glyph_geometry, layout_text, tokenize  # pylint: disable=import-outside-toplevel
    fbox = font_box(font)
    print(f"file:        {args.file}   (SHX Viewer 1.1 rules)")
    print(f"glyphs:      {font.viewer_count}")
    print(f"font box:    {_fmt_box(fbox)}")
    for text in args.glyph:
        code = _number(text)
        if code is None:
            if len(text) != 1:
                raise ValueError(f"--glyph {text!r}: use U+0041, 0x41, 65 or a single character")
            code = tokenize(text, font.kind, _codec(args.code_page))[0]
        g = glyph_geometry(font, code)
        print()
        if g is None:
            print(f"glyph {text}: not in this font")
            continue
        print(f"glyph {text} (code {code}): box {_fmt_box(g.box)}, advance {_fmt(g.advance)}")
        if args.points:
            for pt in g.points:
                print(f"    {_fmt(pt.x):>12} {_fmt(pt.y):>12}  {'draw' if pt.pen else 'move'}")
    if args.text is not None:
        layout = layout_text(font, args.text, args.width_factor, _codec(args.code_page), box=fbox)
        print()
        print(f"text {args.text!r}: width {_fmt(layout.width)} (sum of advances x width factor), "
              f"height {_fmt(layout.height) if layout.height is not None else 'n/a'} (font box height)")
        if layout.missing:
            print(f"  missing:   {', '.join(f'0x{c:X}' for c in layout.missing)} (dropped)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
