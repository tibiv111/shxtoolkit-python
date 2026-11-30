# Copyright (c) 2026 Tibor Váncza
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was
# not distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""The test app's data and formatting, independent of Tk (so it can be tested without a display)."""
from __future__ import annotations

import os
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, List, Optional, Tuple, Union

from shxtoolkit import BIGFONT, SHAPES, UNIFONT, Box, Glyph, Line, ShxFont, TextMeasure, detect_kind, reference_height
from shxtoolkit.glyph import outline
from shxtoolkit.viewer.geometry import build_glyph


@dataclass(frozen=True)
class GlyphRow:
    code: int                # the font's code (big fonts: internal, byte-swapped)
    shown: str               # the code as people write it: U+0041, 0x41, big font 0x889F
    char: str                # the character, when it is clear which one it is
    name: str
    extents: Optional[Box]   # AutoCAD's box, font units
    advance: float
    problems: int
    glyph: Optional[Glyph] = None  # the record itself: a font can hold a code twice


@dataclass(frozen=True)
class LoadedFont:
    path: Path
    font: ShxFont
    rows: Tuple[GlyphRow, ...]
    seconds: float


def shown_code(font: ShxFont, code: int) -> str:
    return f"U+{code:04X}" if font.kind == UNIFONT else f"0x{font.display_code(code):X}"


def char_of(font: ShxFont, code: int) -> str:
    ch = ""
    if font.kind == UNIFONT and not 0xD800 <= code <= 0xDFFF:
        ch = chr(code)
    elif font.kind == SHAPES:
        if code < 256:
            ch = bytes([code]).decode("cp1252", errors="ignore")
        else:
            ch = {256: "°", 257: "±", 258: "∅"}.get(code, "")
    return ch if ch.isprintable() and not ch.isspace() else ""


def load_font(path, progress: Optional[Callable[[int, int], None]] = None) -> LoadedFont:
    """Read a font and build every glyph with AutoCAD's rules."""
    start = time.perf_counter()
    path = Path(path)
    font = ShxFont.load(path)
    glyphs = list(font.glyphs())
    rows: List[GlyphRow] = []
    for i, glyph in enumerate(glyphs):
        o = outline(font, glyph)
        rows.append(GlyphRow(glyph.code, shown_code(font, glyph.code), char_of(font, glyph.code), glyph.name,
                             o.extents(), o.advance, len(o.problems), glyph))
        if progress is not None and i % 250 == 0:
            progress(i, len(glyphs))
    return LoadedFont(path, font, tuple(rows), time.perf_counter() - start)


def parse_code(text: str, font: ShxFont) -> Optional[int]:
    """A code typed as U+0041, 0x41, a decimal number (65; also a single digit: 7 is code 7) or a single other
    character (A); None if it can't be read."""
    t = text.strip()
    try:
        if t[:2].upper() == "U+" or t[:2].lower() == "0x":
            value = int(t[2:], 16)
        elif t and all("0" <= c <= "9" for c in t):
            value = int(t)
        elif len(t) == 1:
            if font.kind == UNIFONT:
                return ord(t)
            raw = t.encode("cp1252")
            return raw[0] if len(raw) == 1 else None
        else:
            return None
    except (ValueError, UnicodeEncodeError):
        return None
    if not 0 <= value <= 0xFFFF:
        return None
    if font.kind == BIGFONT and value > 0xFF:
        value = ((value & 0xFF) << 8) | (value >> 8)  # as shown -> the font's internal code
    return value


def autocad_font_folders(program_files: Optional[List[str]] = None) -> List[Path]:
    """Fonts folders of installed AutoCAD versions (e.g. C:\\Program Files\\Autodesk\\AutoCAD 2026\\Fonts),
    newest name first."""
    if program_files is None:
        program_files = [os.environ.get("ProgramW6432", ""), os.environ.get("ProgramFiles", r"C:\Program Files")]
    found: List[Path] = []
    for root in dict.fromkeys(p for p in program_files if p):  # unique, in order
        for product in sorted(Path(root, "Autodesk").glob("AutoCAD*"), key=_product_order, reverse=True):
            fonts = product / "Fonts"
            if fonts.is_dir() and fonts not in found:
                found.append(fonts)
    return found


def _product_order(folder: Path) -> Tuple[int, bool, str]:
    """Newest release first (the year in the folder name), plain "AutoCAD <year>" before LT, Map 3D and others."""
    match = re.search(r"(\d{4})\s*$", folder.name)
    year = int(match.group(1)) if match else 0
    return year, folder.name == f"AutoCAD {year}", folder.name


def default_font(program_files: Optional[List[str]] = None) -> Optional[Path]:
    """The font the app opens first: txt.shx of the newest installed AutoCAD, or None. The app ships no fonts."""
    candidates = [folder / "txt.shx" for folder in autocad_font_folders(program_files)]
    return next((c for c in candidates if c.is_file()), None)


def list_fonts(folder) -> List[Tuple[Path, str]]:
    """(path, kind) of every .shx file in a folder, sorted by name; unreadable files are left out."""
    out = []
    for path in sorted(Path(folder).glob("*.shx"), key=lambda p: p.name.lower()):
        try:
            with open(path, "rb") as f:
                kind = detect_kind(f.read(32))
        except OSError:
            continue
        if kind:
            out.append((path, kind))
    return out


# ---------------------------------------------------------------------- drawing helpers
def padded(box: Box) -> Box:
    """A box with some room around it; never zero-sized."""
    w, h = box.width, box.height
    if w == 0 and h == 0:
        w = h = 1.0
    elif w == 0:
        w = h
    elif h == 0:
        h = w
    cx, cy = (box.min_x + box.max_x) / 2, (box.min_y + box.max_y) / 2
    return Box(cx - w * 0.55, cy - h * 0.55, cx + w * 0.55, cy + h * 0.55)


def fit_transform(box: Box, width: int, height: int, margin: int = 16) -> Tuple[float, float, float]:
    """(scale, tx, ty) so that screen = (x * scale + tx, ty - y * scale) shows the whole box, centred."""
    box = padded(box)
    scale = max(min((width - 2 * margin) / box.width, (height - 2 * margin) / box.height), 1e-9)
    tx = (width - box.width * scale) / 2 - box.min_x * scale
    ty = (height + box.height * scale) / 2 + box.min_y * scale
    return scale, tx, ty


def union(*boxes: Optional[Box]) -> Optional[Box]:
    real = [b for b in boxes if b is not None]
    if not real:
        return None
    return Box(min(b.min_x for b in real), min(b.min_y for b in real),
               max(b.max_x for b in real), max(b.max_y for b in real))


# ---------------------------------------------------------------------- reports
def fmt(v: float) -> str:
    return f"{v:.6g}"


def fmt_box(box: Optional[Box]) -> str:
    if box is None:
        return "none"
    return (f"x {fmt(box.min_x)} .. {fmt(box.max_x)}, y {fmt(box.min_y)} .. {fmt(box.max_y)}"
            f"   ({fmt(box.width)} x {fmt(box.height)})")


def font_facts(loaded: LoadedFont) -> str:
    font, info = loaded.font, loaded.font.info
    lines = [f"{loaded.path.name}",
             f"{font.kind} {font.version}, {len(loaded.rows)} glyphs",
             f"name: {info.name or '(none)'}",
             f"above {info.above}, below {info.below}, modes {info.modes}",
             f"one text height = {fmt(reference_height(font))} font units"]
    lines += [f"problem: {p}" for p in font.problems]
    return "\n".join(lines)


def glyph_report(font: ShxFont, glyph: Union[Glyph, int], main: Optional[ShxFont] = None) -> str:
    """Everything about one glyph (a record of the font, or a code: its first record): AutoCAD's box, ink box,
    viewer box, end point, segments."""
    if isinstance(glyph, int):
        found = font.lookup(glyph)
        if found is None:
            return f"{shown_code(font, glyph)}: not in this font"
        glyph = found
    code = glyph.code
    o = outline(font, glyph, main)
    v = build_glyph(font, glyph)
    lines = [f"{shown_code(font, code)}  {char_of(font, code)}  name {glyph.name!r}  (font units)",
             f"AutoCAD box : {fmt_box(o.extents())}",
             f"ink box     : {fmt_box(o.ink_box())}",
             f"viewer box  : {fmt_box(v.box if v else None)}   (SHX Viewer 1.1's rule)",
             f"end         : ({fmt(o.end[0])}, {fmt(o.end[1])})   next glyph starts here",
             f"drawn       : {sum(isinstance(s, Line) for s in o.segments)} lines, "
             f"{sum(not isinstance(s, Line) for s in o.segments)} arcs, {len(o.dots)} pen-down dots", ""]
    for s in o.segments[:300]:
        if isinstance(s, Line):
            lines.append(f"  line  ({fmt(s.x0)}, {fmt(s.y0)}) -> ({fmt(s.x1)}, {fmt(s.y1)})")
        else:
            lines.append(f"  arc   centre ({fmt(s.cx)}, {fmt(s.cy)})  r {fmt(s.r)}  "
                         f"{fmt(_degrees(s.start))} -> {fmt(_degrees(s.end))} deg{'  clockwise' if s.clockwise else ''}")
    if len(o.segments) > 300:
        lines.append(f"  ... {len(o.segments) - 300} more")
    lines += [f"  dot   ({fmt(d.x)}, {fmt(d.y)})" for d in o.dots]
    lines += [f"problem: {p}" for p in o.problems]
    lines.append(f"spec: {glyph.spec.hex(' ')}")
    return "\n".join(lines)


def text_report(m: TextMeasure, rotation: float = 0.0) -> str:
    lines = [f"AutoCAD box : {fmt_box(m.extents(rotation))}   (DBText.GeometricExtents)",
             f"ink box     : {fmt_box(m.ink_box(rotation))}",
             f"line box    : {fmt_box(m.line_box(rotation))}",
             f"advance     : {fmt(m.advance)}      glyphs: {len(m.glyphs)}"]
    if m.missing:
        missing = ", ".join(f"{shown_code(font, code)} {char_of(font, code)}".strip() for font, code in m.missing)
        lines.append(f"missing     : {missing}   (drawn as '?')")
    return "\n".join(lines)


def _degrees(radians: float) -> float:
    return radians * 57.29577951308232
