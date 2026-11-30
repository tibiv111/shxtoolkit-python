# shxtoolkit for Python

[![CI](https://github.com/tibiv111/shxtoolkit-python/actions/workflows/ci.yml/badge.svg)](https://github.com/tibiv111/shxtoolkit-python/actions/workflows/ci.yml)

**Measure AutoCAD SHX text without AutoCAD.** `shxtoolkit` reads AutoCAD `.shx` fonts and computes the extents of glyphs and single-line text the way AutoCAD 2026 does, to within 1e-6 of the text height.

The SHX toolkit comes in two packages with the same rules and identical results: **shxtoolkit** for Python (this one) and [**ShxToolkit**](https://github.com/tibiv111/shxtoolkit-dotnet) for .NET.

- Pure Python, standard library only, no compiled parts.
- Reads every SHX kind: shapes fonts (1.0 and 1.1), unifonts, big fonts and extended big fonts.
- Gives AutoCAD's box (`DBText.GeometricExtents`), the tight ink box, the line box, the advance and the drawn polylines, for any height, width factor, oblique angle, rotation and mirroring, with the lines of underline, overline and strike-through.
- Understands AutoCAD's text codes: `%%d %%p %%c %%% %%nnn`, `\U+xxxx`, `\M+nxxxx`, big fonts and the Windows code pages, with Windows' own tables built in (the same results on every platform).
- Never raises on damaged font data; problems are reported.
- Comes with a command-line tool and a small Tk app for looking at fonts.

## Contents

- [Installation](#installation)
- [Quick start](#quick-start)
- [Concepts](#concepts)
- [API overview](#api-overview)
- [Command-line tool](#command-line-tool)
- [SHX Test App](#shx-test-app)
- [How AutoCAD measures SHX text](#how-autocad-measures-shx-text)
- [Accuracy and limits](#accuracy-and-limits)
- [Fonts](#fonts)
- [Testing](#testing)
- [License](#license)

## Installation

```text
pip install shxtoolkit
```

Python 3.9 or later; CI runs the tests on Python 3.9, 3.14 and 3.15, on Windows and Linux. There are no dependencies, so copying the `shxtoolkit` folder next to your code works as well.

## Quick start

```python
from shxtoolkit import ShxFont, TextStyle, fit_text, glyph_outline, measure_text

font = ShxFont.load(r"C:\Program Files\Autodesk\AutoCAD 2026\Fonts\romans.shx")

# A text as AutoCAD would place it
style = TextStyle(font, height=2.5, width_factor=0.8, oblique_degrees=15)
text = measure_text(style, "Ø25 %%p0.1")

text.extents(rotation_degrees=30, position=(100, 50))  # as DBText.GeometricExtents
# Box(min_x=99.5776..., min_y=50.1429..., max_x=112.3718..., max_y=59.6429...)
text.ink_box(rotation_degrees=30, position=(100, 50))  # tighter: only what is drawn
text.advance                                           # 15.1429...: where the next character would start
text.missing                                           # characters the font lacks (drawn as "?")

# Justified text: where AutoCAD puts the insertion point for a centred text at (100, 50)
text.insertion_point((100, 50), "center", "middle", rotation_degrees=30)

# Fit text between two points: the width factor (and rotation) AutoCAD gives it
fitted, rotation = fit_text(style, "Ø25 %%p0.1", (0, 0), (40, 0), "fit")

# One glyph, in font units
a = glyph_outline(font, ord("A"))
a.extents(), a.end      # Box(min_x=1.0, min_y=0.0, max_x=17.0, max_y=21.0), (18.0, 0.0)

for polyline in text.lines():  # the drawn text; arcs as chords of at most 5 degrees
    ...
```

A style with a big font, on a system whose code page is 932 (ANSI_932):

```python
style = TextStyle(ShxFont.load("txt.shx"), big_font=ShxFont.load("bigfont.shx"), height=3, code_page=932)
m = measure_text(style, r"図面 \M+18A9F")
```

**Code pages:** AutoCAD converts characters with the code page of the system it runs on (SYSCODEPAGE; DWGCODEPAGE shows the same, for every drawing). `code_page` takes that number or a name: `932`, `"cp932"`, `"ANSI_932"`. `CODE_PAGES` lists the 15 Windows ANSI code pages. Their tables ship with the package and convert exactly as Windows does (no best fit), so the results do not depend on the platform or the Python version; `shxtoolkit.codepage.get(932).encode("あ")` gives the bytes. A table is read the first time its code page is used.

## Concepts

- **Font units:** glyph coordinates as stored in the font. One unit of text height is `reference_height(font)` font units, usually the font's *above* value.
- **Drawing units:** `TextMeasure` results, with the insertion point at the origin unless you pass a position. Angles are in degrees, except `Arc` angles, which are in radians.
- **The boxes of a text:**

  | Box | What it is | Use it for |
  | --- | --- | --- |
  | `extents()` | AutoCAD's box: what `DBText.GeometricExtents` returns. It is looser than the ink for arcs and for slanted or rotated text. | Matching AutoCAD: zoom extents, selection, clash checks against AutoCAD's numbers |
  | `text_box()` | The unslanted box `extents()` starts from | The text's own frame |
  | `ink_box()` | The tight box of the drawn lines and arcs, after every transformation | Layout, labels and collisions where the visible ink matters |
  | `justification_box()` | The box AutoCAD justifies by. Leading and trailing spaces count. | Centring, right-aligning, measuring widths as AutoCAD does |
  | `line_box()` | The line cell: from the insertion point to the advance, and from −below to +above | Line spacing |

- **Missing characters:** a character the font lacks is drawn with the font's "?", as AutoCAD does. It is listed in `TextMeasure.missing` as (font, code). A character the style has no code for (not in the code page, beyond U+FFFF in a unifont, a user-defined character) is listed with the main font and its Unicode code point; a `\M+` code that is no character, in a style without a big font, with its four hex digits.
- **Problems:** damaged data is reported in `ShxFont.problems` and `GlyphOutline.problems`. The only exception raised is `ShxFormatError`, for data that is not an `.shx` file at all.

## API overview

| Name | What it gives |
| --- | --- |
| `ShxFont.load(path)`, `ShxFont(data)`, `detect_kind(data)` | A font: `kind`, `version`, `info` (name, above, below, modes, extended), `glyphs()`, `lookup(code)`, `ranges`, `display_code(code)`, `problems` |
| `glyph_outline(font, code, main_font=None)` | A `GlyphOutline` in font units: `segments` (`Line`, `Arc`), `dots` (pen-down points), `end`, `advance`, `extents()`, `ink_box()`, `polylines()`, `problems` |
| `TextStyle(font, big_font, height, width_factor, oblique_degrees, backward, upside_down, code_page)` | A text style, as in AutoCAD; `code_page` is the system's code page (default 1252), a number or a name |
| `CODE_PAGES`, `shxtoolkit.codepage` | The supported code pages; `codepage.get(n)` gives `encode(ch)`, `decode_pair(lead, trail)`, `is_lead_byte(b)` |
| `measure_text(style, text)` | A `TextMeasure`: `glyphs`, `end`, `advance`, `missing`, `decorations` (the lines of `%%u`, `%%o`, `%%k`: kind `"u"`, `"o"` or `"k"` and points, in the text frame before width factor and slant); `extents()`, `ink_box()`, `line_box()`, `lines()` (each taking rotation and position); `text_box()`, `justification_box()`, `alignment_offset(h, v)`, `insertion_point(alignment_point, h, v, rotation_degrees)` |
| `fit_text(style, text, first, second, "fit" or "aligned")` | The style AutoCAD gives aligned or fit text between two points, and its rotation |
| `HORIZONTAL`, `VERTICAL` | The justification names: left, center, right, aligned, middle, fit; baseline, bottom, middle, top |
| `encode_text(text, style)`, `measure_codes(style, codes)` | The (font, glyph code) of every character, and placement from such codes |
| `reference_height(font)` | Font units per unit of text height |
| `Box`, `Line`, `Arc`, `Dot` | Result types (named tuples) |
| `shxtoolkit.viewer` | Compatibility mode: the glyph boxes, text layout and pixels that SHX Viewer 1.1 shows |

Glyph codes of big fonts are the two stored code bytes read first byte high, which is the character code with its bytes swapped. `display_code` turns a code into its usual written form.

## Command-line tool

```text
python -m shxtoolkit FONT [--bigfont FILE] [--glyph G]... [--points]
                   [--text T] [--height H] [--width-factor W] [--oblique DEG] [--rotation DEG]
                   [--backward] [--upside-down] [--code-page CP] [--viewer]
```

```text
python -m shxtoolkit romans.shx --glyph A --glyph 0x42 --points
python -m shxtoolkit romans.shx --text "ABC" --height 2.5 --width-factor 0.8 --rotation 30
python -m shxtoolkit txt.shx --bigfont bigfont.shx --code-page cp932 --text "\M+18A9F"
python -m shxtoolkit romans.shx --viewer --glyph A     # SHX Viewer 1.1's numbers instead
```

## SHX Test App

`shxtoolkit.app` is a small Tk app that shows what the library computes:

```text
python -m shxtoolkit.app [FONT]
```

- **Glyph list:** every glyph with its size and advance. *Go to code* accepts `U+0041`, `0x41`, `65` or `A`.
- **Glyph tab:** the glyph in font units, with overlays for AutoCAD's box, the ink box, SHX Viewer's box, the line cell and the pen-down points, plus a list of every line and arc.
- **Text tab:** a text with height, width factor, oblique angle, rotation, mirroring and code page, drawn with its three boxes and their numbers.
- **Navigation:** the mouse wheel zooms, dragging pans, a double-click fits.

Tk comes with the standard Python installer on Windows. The library itself does not need Tk.

## How AutoCAD measures SHX text

- **Scale:**
  - one text height is the font's *above* value in font units;
  - an extended big font uses its height field;
  - a big font whose information record starts with 0 uses 8.
- **Placement:** each glyph starts where the previous one left the pen, in x and in y.
- **What counts in the box:**
  - both ends of every drawn line;
  - every point where the pen is put down; right after a pop, the point where the pen was before the pop;
  - an arc up to 180° counts with the rectangle of its chord and sagitta, a longer arc with its circle's box;
  - an arc that turns back along the previous arc (same circle, other direction) is boxed together with it, as one arc of both sweeps; a joined pair is not joined again.
- **Arcs:**
  - drawn whatever the pen state;
  - an octant arc with a count of 0 is a full circle, or nothing when the style's main font is a shapes font;
  - fractional-arc offsets are rounded to whole degrees.
- **Transformations:**
  - the width factor scales x;
  - the oblique angle shears by its tangent;
  - backward mirrors x at the insertion point;
  - upside down mirrors y at the baseline;
  - rotation and position place the result.
- **Extents:** AutoCAD boxes the unslanted text, transforms the box's four corners and boxes them again. In a tilted plane it boxes those corners in 3D.
- **Justification:**
  - **The justification box** spans the drawn glyphs, plus the whole cell (pen start to pen end) of glyphs that draw nothing, such as spaces, plus the lines of `%%u`, `%%o`, `%%k`.
  - **Horizontal:** center and middle use the middle of that box, right its right edge.
  - **Vertical:**
    - bottom is the descent (the font's *below*; the big font's when the style has one);
    - middle is half the height, top the height;
    - middle text uses the middle of the box.
  - **Mirroring** reverses the offsets; they are not slanted.
  - **Aligned** scales the height and **fit** the width factor, so the box's right edge reaches the second point. For a text that is only a line, whose box ends left of the start, the scale is the distance over that edge's distance from the start. Backward text turns by 180°.
- **Special characters:**
  - `%%d`, `%%p`, `%%c` are ° ± ∅. Shapes fonts use codes 256–258 for them; version-1.0 shapes fonts then try the DOS codes 0xF8, 0xF1, 0xED, then 127–129.
  - `%%nnn` is code nnn of the main font.
  - `%%u`, `%%o`, `%%k` switch underline, overline and strike-through on and off; a line the text does not switch off runs to the end.
- **The lines of `%%u`, `%%o`, `%%k`:**
  - **Path:** a line runs through the pen position of every character it covers, from where it starts to where it ends, each at its own pen height, 0.15 text heights to the left:
    - underline: 0.2 text heights below the pen;
    - overline: 1.2 above;
    - strike-through: 0.5 above.
  - **Width factor:** it scales the line, shift included.
  - **Empty line:** a line over no character is a point.
  - **Blank characters:** with a line in the text, a unifont glyph that draws nothing (a space) counts in the box with its cell; in shapes fonts it does not.
  - **Boxing:** the lines are boxed with the text and transformed like it.
- **Code pages** are Windows' own tables, without best fit, for every drawing the system's (SYSCODEPAGE). They include the characters Windows gives the bytes a code page leaves undefined (C1 controls, private-use characters).
- **Characters in a shapes font**, in this order:
  1. the drawing's code page; a C1 control character (U+0080–U+009F) is the byte of the same value;
  2. the big font, for a code the main font lacks (codes below 0x80 and 0xA1–0xDF);
  3. the other Windows code pages (1250–1258, 874): the first code the font has;
  4. otherwise the main font's "?".
- **Missing characters** are drawn with the main font's "?".
- **Big fonts:**
  - a character goes to the big font when it is two bytes in the drawing's code page and the first byte is in the big font's ranges;
  - in a unifont style, a character below 0x80 that the big font has (such as its space) comes from the big font;
  - subshapes the big font lacks come from the main font, at the main font's size.
- **`\M+nXXXX`:**
  - n is the code page: 1 = 932, 2 = 950, 3 = 949, 4 = Johab, 5 = 936;
  - when the two bytes are one character there, the text holds that character; a user-defined character is drawn as "?";
  - otherwise the raw code goes to the big font.

## Accuracy and limits

**Checked against AutoCAD 2026:**

- **13,686 extents reported by AutoCAD:** every glyph of 63 fonts, strings in every font, 112 combinations of height, width factor, slant, rotation and mirroring, and 400+ big-font texts. **All match within 1e-6 × text height.**
- **1,844 entities AutoCAD created and placed:**
  - all 15 justifications with mirroring and rotation, also for texts with underline, overline and strike-through;
  - text in tilted planes;
  - attribute references of rotated, scaled, mirrored and tilted blocks, and attribute definitions;
  - fields;
  - a drawing read back as a side database;
  - styles with each big font.

  Extents and placement match within 1e-6 × text height.
- **436 texts with underline, overline and strike-through** in 11 fonts: lines that start or end mid-text, spaces, descenders, empty lines, with heights, width factor, slant, rotation and mirroring. Every box matches.
- **2,248 single characters in 8 shapes fonts**, covering Latin-1, DOS code page 437, Greek, Cyrillic, Hebrew, Arabic, Baltic, Turkish, Vietnamese, Thai, C1 controls and the characters Windows gives undefined bytes: every one draws the same glyph as in AutoCAD.

There are no known differences in the measured cases.

Not modelled:

- vertical text;
- MText: its layout (wrapping, inline formats, stacks, columns) is AutoCAD's own. The .NET package measures MText inside AutoCAD, where every line of its layout is a single-line text that this library measures exactly.

Measured on an ANSI_1252 system. For other systems the library follows the same rules with that system's code page, which converts exactly as Windows does.

`lines()` and `polylines()` draw the true arcs; AutoCAD's arc rectangles are a measuring rule only.

## Fonts

No fonts are included. Use the `.shx` files of your AutoCAD installation (for example `C:\Program Files\Autodesk\AutoCAD 2026\Fonts`) or your own; their licences apply.

## Testing

In the repository folder:

```text
python -m unittest discover -s tests -t .
```

The tests build small fonts in memory, so they need no font files and no AutoCAD.

## License

Copyright (c) 2026 Tibor Váncza. shxtoolkit is licensed under the [Mozilla Public License 2.0](https://mozilla.org/MPL/2.0/) (MPL-2.0); the full text is in `LICENSE`.

- You may use shxtoolkit in any project, open or closed source, commercial or not.
- If you share a changed version of shxtoolkit's own files, those files stay under the MPL-2.0 and their source must be made available.
- Bug reports and pull requests are welcome.

AutoCAD is a registered trademark of Autodesk, Inc. The SHX toolkit is not affiliated with or endorsed by Autodesk or by the makers of SHX Viewer.
