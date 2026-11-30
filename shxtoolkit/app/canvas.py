# Copyright (c) 2026 Tibor Váncza
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was
# not distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""A Tk canvas that shows world coordinates (y up), with fit, wheel zoom and drag pan."""
from __future__ import annotations

import tkinter as tk
from typing import Callable, Iterable, Optional, Sequence, Tuple

from shxtoolkit import Box

from .model import fit_transform


class WorldCanvas(tk.Canvas):
    """Owners set `draw` (called with the canvas after every view change) and call fit(box)."""

    def __init__(self, master, **options):
        options.setdefault("background", "white")
        options.setdefault("highlightthickness", 0)
        super().__init__(master, **options)
        self.draw: Optional[Callable[["WorldCanvas"], None]] = None
        self.world: Optional[Box] = None
        self.scale, self.tx, self.ty = 1.0, 0.0, 0.0
        self._drag: Optional[Tuple[int, int]] = None
        self.bind("<Configure>", lambda e: self.fit())
        self.bind("<MouseWheel>", self._wheel)
        self.bind("<ButtonPress-1>", self._press)
        self.bind("<B1-Motion>", self._move)
        self.bind("<Double-Button-1>", lambda e: self.fit())

    # ------------------------------------------------------------------ view
    def fit(self, world: Optional[Box] = None) -> None:
        """Show the whole world box (the last one when none is given)."""
        if world is not None:
            self.world = world
        if self.world is not None:
            self.scale, self.tx, self.ty = fit_transform(self.world, max(self.winfo_width(), 50),
                                                         max(self.winfo_height(), 50))
        self.redraw()

    def redraw(self) -> None:
        self.delete("all")
        if self.draw is not None:
            self.draw(self)

    def to_screen(self, x: float, y: float) -> Tuple[float, float]:
        return x * self.scale + self.tx, self.ty - y * self.scale

    def _wheel(self, event) -> None:
        factor = 1.25 if event.delta > 0 else 0.8
        wx, wy = (event.x - self.tx) / self.scale, (self.ty - event.y) / self.scale
        self.scale *= factor
        self.tx, self.ty = event.x - wx * self.scale, event.y + wy * self.scale
        self.redraw()

    def _press(self, event) -> None:
        self._drag = (event.x, event.y)

    def _move(self, event) -> None:
        if self._drag is not None:
            self.tx += event.x - self._drag[0]
            self.ty += event.y - self._drag[1]
            self._drag = (event.x, event.y)
            self.redraw()

    # ------------------------------------------------------------------ drawing in world units
    def polyline(self, points: Sequence[Tuple[float, float]], **options) -> None:
        if len(points) >= 2:
            flat = [c for p in points for c in self.to_screen(*p)]
            self.create_line(*flat, **options)

    def box(self, box: Optional[Box], **options) -> None:
        if box is not None:
            x0, y0 = self.to_screen(box.min_x, box.min_y)
            x1, y1 = self.to_screen(box.max_x, box.max_y)
            self.create_rectangle(x0, y1, x1, y0, **options)

    def dot(self, x: float, y: float, radius: float = 3, **options) -> None:
        sx, sy = self.to_screen(x, y)
        self.create_oval(sx - radius, sy - radius, sx + radius, sy + radius, **options)

    def cross(self, x: float, y: float, size: float = 6, **options) -> None:
        sx, sy = self.to_screen(x, y)
        self.create_line(sx - size, sy, sx + size, sy, **options)
        self.create_line(sx, sy - size, sx, sy + size, **options)

    def axes(self, color: str = "#d0d0d0") -> None:
        """The x axis (baseline) and the y axis across the whole canvas."""
        w, h = self.winfo_width(), self.winfo_height()
        ox, oy = self.to_screen(0, 0)
        self.create_line(0, oy, w, oy, fill=color)
        self.create_line(ox, 0, ox, h, fill=color)

    def legend(self, items: Iterable[Tuple[str, str]]) -> None:
        y = 8
        for text, color in items:
            self.create_text(8, y, text=text, fill=color, anchor="nw", font=("Segoe UI", 9))
            y += 16
