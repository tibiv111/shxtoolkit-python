SHX Test App
============

A small Windows tool that opens AutoCAD .shx fonts and shows how AutoCAD measures their glyphs and
text: the box AutoCAD reports, the tight box of the drawn lines, the advance and the line height.

Starting it
-----------
Unzip the folder anywhere and double-click ShxTestApp.exe. Nothing is installed and no settings are
saved. The program is not signed, so Windows may show "Windows protected your PC" the first time:
click "More info", then "Run anyway".

Fonts
-----
No fonts are included. If AutoCAD is installed, the app opens txt.shx from AutoCAD's Fonts folder
(for example C:\Program Files\Autodesk\AutoCAD 2026\Fonts). Otherwise use "Open..." to pick any
.shx file; the "Font" list then shows the other fonts in the same folder.

What you see
------------
- Left: the font's details and every glyph with its width, height and advance (font units).
  "Go to code" accepts U+0041, 0x41, 65 or a single character.
- Glyph tab: the selected glyph. Switch on AutoCAD's box (red), the ink box (green),
  SHX Viewer's box (blue), the line cell from -below to +above (grey) and the pen-down points.
  Below the drawing every line and arc is listed with its numbers.
- Text tab: type a text and set height, width factor, oblique angle, rotation, backward,
  upside down and the drawing's code page. Pick a big font in the toolbar for Asian text.
  The red box is what AutoCAD reports for a TEXT entity (GeometricExtents); green is the ink.
- Mouse wheel zooms, dragging pans, double-click fits the drawing to the window.

The numbers follow AutoCAD 2026's own measurements: over 13,000 test cases on the 75 fonts that ship
with AutoCAD agree exactly. Not covered: MTEXT formatting and vertical text.

Licences
--------
SHX Test App is part of shxtoolkit, the SHX toolkit for Python: Copyright (c) 2026 Tibor Váncza,
licensed under the Mozilla Public License 2.0 (LICENSE.txt). Source code:
https://github.com/tibiv111/shxtoolkit-python
The exe contains Python (LICENSE-Python.txt, with the libraries Python ships) and Tcl/Tk
(LICENSE-Tcl-Tk.txt).
AutoCAD is a registered trademark of Autodesk, Inc. This app is not affiliated with or endorsed by
Autodesk.
