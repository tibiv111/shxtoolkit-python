# Copyright (c) 2026 Tibor Váncza
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was
# not distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""A text measured with a text style, drawn in drawing units with AutoCAD's box, the ink box and the line box."""
from __future__ import annotations

import math
import tkinter as tk
from tkinter import ttk
from typing import Optional

from shxtoolkit import ShxFont, TextMeasure, TextStyle, measure_text

from .canvas import WorldCanvas
from .model import text_report, union

CODE_PAGES = tuple(f"cp{n}" for n in (1252, 1250, 1251, 1253, 1254, 1255, 1256, 1257, 1258, 874,
                                       932, 936, 949, 950, 1361))
COLORS = {"acad": "#d62728", "ink": "#2ca02c", "line": "#a0a0a0", "text": "#202020", "insert": "#9467bd"}


class TextView(ttk.Frame):
    def __init__(self, master):
        super().__init__(master)
        form = ttk.Frame(self)
        form.pack(fill="x", padx=4, pady=4)
        self.text = tk.StringVar(value="ABC abc 123 %%c50 %%d")
        self.height = tk.StringVar(value="1")
        self.width = tk.StringVar(value="1")
        self.oblique = tk.StringVar(value="0")
        self.rotation = tk.StringVar(value="0")
        self.backward = tk.BooleanVar(value=False)
        self.upside = tk.BooleanVar(value=False)
        self.code_page = tk.StringVar(value="cp1252")

        ttk.Label(form, text="Text").grid(row=0, column=0, sticky="w")
        ttk.Entry(form, textvariable=self.text, width=60, font=("Segoe UI", 11)).grid(
            row=0, column=1, columnspan=9, sticky="we", padx=4)
        for col, (label, var) in enumerate((("Height", self.height), ("Width factor", self.width),
                                            ("Oblique °", self.oblique), ("Rotation °", self.rotation))):
            ttk.Label(form, text=label).grid(row=1, column=2 * col, sticky="w", pady=4)
            ttk.Entry(form, textvariable=var, width=8).grid(row=1, column=2 * col + 1, sticky="w", padx=4)
        ttk.Checkbutton(form, text="Backward", variable=self.backward).grid(row=1, column=8, padx=4)
        ttk.Checkbutton(form, text="Upside down", variable=self.upside).grid(row=1, column=9, padx=4)
        ttk.Label(form, text="Code page").grid(row=2, column=0, sticky="w")
        ttk.Combobox(form, textvariable=self.code_page, values=CODE_PAGES, width=8, state="readonly").grid(
            row=2, column=1, sticky="w", padx=4)
        self.fonts_label = ttk.Label(form, text="")
        self.fonts_label.grid(row=2, column=2, columnspan=6, sticky="w")
        ttk.Button(form, text="Fit", command=lambda: self.canvas.fit()).grid(row=2, column=9, sticky="e")
        form.columnconfigure(9, weight=1)

        panes = ttk.PanedWindow(self, orient="vertical")
        panes.pack(fill="both", expand=True)
        self.canvas = WorldCanvas(panes, height=380)
        self.canvas.draw = self._draw
        panes.add(self.canvas, weight=3)
        self.report = tk.Text(panes, height=6, wrap="none", font=("Consolas", 9), state="disabled")
        panes.add(self.report, weight=1)

        self.main: Optional[ShxFont] = None
        self.big: Optional[ShxFont] = None
        self.measure: Optional[TextMeasure] = None
        self.rotation_value = 0.0
        self._pending: Optional[str] = None
        for var in (self.text, self.height, self.width, self.oblique, self.rotation, self.backward, self.upside,
                    self.code_page):
            var.trace_add("write", lambda *_: self._schedule())

    def set_fonts(self, main: Optional[ShxFont], big: Optional[ShxFont], names: str = "") -> None:
        """The style's fonts; None as the main font clears the tab (names then says why)."""
        self.main, self.big = main, big
        self.fonts_label.configure(text=names)
        if main is None:
            self._clear("")
            return
        self.update_now()

    def _clear(self, message: str) -> None:
        """No measurement: the report shows the message and the drawing is cleared."""
        self.measure = None
        self._show_report(message)
        self.canvas.redraw()

    def _schedule(self) -> None:
        if self._pending is not None:
            self.after_cancel(self._pending)
        self._pending = self.after(150, self.update_now)

    def update_now(self) -> None:
        """Measure the text with the current settings and redraw."""
        self._pending = None
        if self.main is None:
            return
        try:
            height, width, oblique, rotation = (float(v.get()) for v in (self.height, self.width, self.oblique,
                                                                         self.rotation))
        except ValueError:
            self._clear("Height, width factor, oblique and rotation must be numbers.")
            return
        if not all(math.isfinite(v) for v in (height, width, oblique, rotation)):
            self._clear("Height, width factor, oblique and rotation must be finite numbers.")
            return
        if abs(oblique) > 85:
            self._clear("The oblique angle must be between -85 and 85 degrees, as in AutoCAD.")
            return
        try:
            style = TextStyle(self.main, self.big, height, width, oblique, self.backward.get(), self.upside.get(),
                              self.code_page.get())
        except ValueError as e:
            self._clear(str(e))
            return
        self.measure = measure_text(style, self.text.get())
        self.rotation_value = rotation
        self._show_report(text_report(self.measure, rotation))
        m = self.measure
        self.canvas.fit(union(m.extents(rotation), m.line_box(rotation)))

    def _show_report(self, text: str) -> None:
        self.report.configure(state="normal")
        self.report.delete("1.0", "end")
        self.report.insert("1.0", text)
        self.report.configure(state="disabled")

    def _draw(self, c: WorldCanvas) -> None:
        m = self.measure
        if m is None:
            return
        r = self.rotation_value
        c.axes()
        c.box(m.line_box(r), outline=COLORS["line"], dash=(2, 3))
        for line in m.lines(r, max_angle_degrees=2):
            c.polyline(line, fill=COLORS["text"], width=2, capstyle="round", joinstyle="round")
        c.box(m.extents(r), outline=COLORS["acad"])
        c.box(m.ink_box(r), outline=COLORS["ink"], dash=(5, 3))
        c.cross(0, 0, 7, fill=COLORS["insert"])
        c.legend([("text (AutoCAD rules)", COLORS["text"]), ("AutoCAD box (GeometricExtents)", COLORS["acad"]),
                  ("ink box", COLORS["ink"]), ("line box", COLORS["line"]), ("+ insertion point", COLORS["insert"])])
