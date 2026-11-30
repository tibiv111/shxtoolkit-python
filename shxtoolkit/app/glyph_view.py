# Copyright (c) 2026 Tibor Váncza
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was
# not distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""One glyph, drawn in font units, with AutoCAD's box, the ink box and the viewer's box as overlays."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import Optional

from shxtoolkit import Box, Glyph, ShxFont
from shxtoolkit.glyph import outline
from shxtoolkit.viewer.geometry import build_glyph

from .canvas import WorldCanvas
from .model import glyph_report, union

COLORS = {"acad": "#d62728", "ink": "#2ca02c", "viewer": "#1f77b4", "cell": "#a0a0a0", "dots": "#ff7f0e",
          "end": "#9467bd", "ink_line": "#202020"}


class GlyphView(ttk.Frame):
    def __init__(self, master):
        super().__init__(master)
        bar = ttk.Frame(self)
        bar.pack(fill="x", padx=4, pady=4)
        self.show_acad = tk.BooleanVar(value=True)
        self.show_ink = tk.BooleanVar(value=False)
        self.show_viewer = tk.BooleanVar(value=False)
        self.show_cell = tk.BooleanVar(value=True)
        self.show_dots = tk.BooleanVar(value=True)
        for text, var in (("AutoCAD box", self.show_acad), ("Ink box", self.show_ink),
                          ("Viewer box", self.show_viewer), ("Line cell", self.show_cell),
                          ("Pen-down dots", self.show_dots)):
            ttk.Checkbutton(bar, text=text, variable=var, command=self._redraw).pack(side="left", padx=4)
        ttk.Button(bar, text="Fit", command=lambda: self.canvas.fit()).pack(side="right")
        ttk.Label(bar, text="wheel: zoom, drag: pan").pack(side="right", padx=8)

        panes = ttk.PanedWindow(self, orient="vertical")
        panes.pack(fill="both", expand=True)
        self.canvas = WorldCanvas(panes, height=420)
        self.canvas.draw = self._draw
        panes.add(self.canvas, weight=3)
        details = ttk.Frame(panes)
        self.details = tk.Text(details, height=10, wrap="none", font=("Consolas", 9))
        scroll = ttk.Scrollbar(details, command=self.details.yview)
        self.details.configure(yscrollcommand=scroll.set, state="disabled")
        scroll.pack(side="right", fill="y")
        self.details.pack(side="left", fill="both", expand=True)
        panes.add(details, weight=1)

        self.font: Optional[ShxFont] = None
        self.outline = None
        self.viewer_box: Optional[Box] = None

    def show(self, font: ShxFont, glyph: Glyph, main: Optional[ShxFont] = None) -> None:
        """Draw a glyph (a record of the font). For a big font, `main` supplies the subshapes the big font lacks."""
        self.font = font
        self.outline = outline(font, glyph, main)
        self.viewer_box = build_glyph(font, glyph).box
        text = glyph_report(font, glyph, main)
        self.details.configure(state="normal")
        self.details.delete("1.0", "end")
        self.details.insert("1.0", text)
        self.details.configure(state="disabled")
        self.canvas.fit(self._world())

    def _cell(self) -> Optional[Box]:
        if self.font is None or self.outline is None:
            return None
        info = self.font.info
        return Box(min(0.0, self.outline.advance), -float(info.below), max(0.0, self.outline.advance),
                   float(info.above))

    def _world(self) -> Box:
        o = self.outline
        if o is None:
            return Box(0, 0, 1, 1)
        end = Box(o.end[0], o.end[1], o.end[0], o.end[1])
        return union(o.extents(), self._cell(), end, Box(0, 0, 0, 0))

    def _redraw(self) -> None:
        self.canvas.redraw()

    def _draw(self, c: WorldCanvas) -> None:
        o = self.outline
        if o is None:
            return
        c.axes()
        if self.show_cell.get():
            c.box(self._cell(), outline=COLORS["cell"], dash=(2, 3))
        for line in o.polylines(max_angle_degrees=2):
            c.polyline(line, fill=COLORS["ink_line"], width=2, capstyle="round", joinstyle="round")
        if self.show_dots.get():
            for d in o.dots:
                c.dot(d.x, d.y, 3, outline=COLORS["dots"], fill=COLORS["dots"])
        if self.show_acad.get():
            c.box(o.extents(), outline=COLORS["acad"])
        if self.show_ink.get():
            c.box(o.ink_box(), outline=COLORS["ink"], dash=(5, 3))
        if self.show_viewer.get():
            c.box(self.viewer_box, outline=COLORS["viewer"], dash=(1, 3))
        c.cross(0, 0, 6, fill="#606060")
        c.cross(o.end[0], o.end[1], 5, fill=COLORS["end"])
        legend = [("glyph (AutoCAD rules)", COLORS["ink_line"]), ("+ origin / end point", COLORS["end"])]
        if self.show_acad.get():
            legend.append(("AutoCAD box", COLORS["acad"]))
        if self.show_ink.get():
            legend.append(("ink box", COLORS["ink"]))
        if self.show_viewer.get():
            legend.append(("viewer box", COLORS["viewer"]))
        if self.show_cell.get():
            legend.append(("line cell: -below .. above", COLORS["cell"]))
        c.legend(legend)
