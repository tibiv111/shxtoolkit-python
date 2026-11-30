# Copyright (c) 2026 Tibor Váncza
# This Source Code Form is subject to the terms of the Mozilla Public License, v. 2.0. If a copy of the MPL was
# not distributed with this file, You can obtain one at https://mozilla.org/MPL/2.0/.

"""The test app's main window: font pickers, the glyph list, and the glyph and text views."""
from __future__ import annotations

import os
import queue
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Dict, List, Optional, Tuple

from shxtoolkit import BIGFONT, ShxFont, ShxFormatError

from .glyph_view import GlyphView
from .model import (LoadedFont, autocad_font_folders, default_font, font_facts, fmt, list_fonts, load_font,
                    parse_code)
from .text_view import TextView

NO_BIG_FONT = "(none)"


class App(tk.Tk):
    def __init__(self, path: Optional[str] = None):
        super().__init__()
        self.title("SHX Test App")
        self.geometry("1280x800")
        self.loaded: Optional[LoadedFont] = None
        self.big_font: Optional[ShxFont] = None
        self.folder: Optional[Path] = None           # the folder the pickers list
        self.fonts: List[Tuple[Path, str]] = []
        self._iid_by_code: Dict[int, str] = {}
        self._job = 0
        self._queue: "queue.Queue[tuple]" = queue.Queue()

        bar = ttk.Frame(self)
        bar.pack(fill="x", padx=6, pady=6)
        ttk.Button(bar, text="Open...", command=self.choose_file).pack(side="left")
        ttk.Label(bar, text="Font").pack(side="left", padx=(12, 4))
        self.font_choice = ttk.Combobox(bar, width=28, state="readonly")
        self.font_choice.pack(side="left")
        self.font_choice.bind("<<ComboboxSelected>>", lambda e: self._pick_font())
        ttk.Label(bar, text="Big font (for text)").pack(side="left", padx=(12, 4))
        self.big_choice = ttk.Combobox(bar, width=24, state="readonly")
        self.big_choice.pack(side="left")
        self.big_choice.bind("<<ComboboxSelected>>", lambda e: self._pick_big_font())
        self.status = ttk.Label(bar, text="Open an .shx file", anchor="e")
        self.status.pack(side="right", fill="x", expand=True)

        panes = ttk.PanedWindow(self, orient="horizontal")
        panes.pack(fill="both", expand=True, padx=6, pady=(0, 6))
        left = ttk.Frame(panes)
        panes.add(left, weight=1)
        self.facts = ttk.Label(left, text="", justify="left", wraplength=360)
        self.facts.pack(fill="x", pady=(0, 6))
        goto = ttk.Frame(left)
        goto.pack(fill="x")
        ttk.Label(goto, text="Go to code").pack(side="left")
        self.goto = ttk.Entry(goto, width=12)
        self.goto.pack(side="left", padx=4)
        self.goto.bind("<Return>", lambda e: self.go_to(self.goto.get()))
        ttk.Label(goto, text="U+0041, 0x41, 65 or A (digits are a code)").pack(side="left")
        tree_frame = ttk.Frame(left)
        tree_frame.pack(fill="both", expand=True, pady=(4, 0))
        columns = ("code", "char", "name", "width", "height", "advance", "problems")
        self.tree = ttk.Treeview(tree_frame, columns=columns, show="headings", selectmode="browse")
        for col, text, width in (("code", "Code", 70), ("char", "", 30), ("name", "Name", 80),
                                 ("width", "W", 50), ("height", "H", 50), ("advance", "Adv", 50),
                                 ("problems", "!", 25)):
            self.tree.heading(col, text=text)
            self.tree.column(col, width=width, stretch=col == "name", anchor="w" if col == "name" else "e")
        scroll = ttk.Scrollbar(tree_frame, command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.tree.pack(side="left", fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", lambda e: self._show_selected())

        tabs = ttk.Notebook(panes)
        panes.add(tabs, weight=3)
        self.glyph_view = GlyphView(tabs)
        self.text_view = TextView(tabs)
        tabs.add(self.glyph_view, text="Glyph")
        tabs.add(self.text_view, text="Text")

        self._poll_id = self.after(100, self._poll)
        if path:
            self.open(path)

    def destroy(self) -> None:
        self.after_cancel(self._poll_id)
        super().destroy()

    # ------------------------------------------------------------------ fonts
    def choose_file(self) -> None:
        if self.folder is not None:
            start = str(self.folder)
        else:
            folders = autocad_font_folders()
            start = str(folders[0]) if folders else os.getcwd()
        path = filedialog.askopenfilename(title="Open SHX font", initialdir=start,
                                          filetypes=[("SHX fonts", "*.shx"), ("All files", "*.*")])
        if path:
            self.open(path)

    def open(self, path) -> None:
        """Load a font in the background; once it is loaded, list the other fonts of its folder."""
        path = Path(path)
        self._job += 1
        job = self._job
        self.status.configure(text=f"Loading {path.name} ...")
        threading.Thread(target=self._load, args=(job, path), daemon=True).start()

    def _load(self, job: int, path: Path) -> None:
        try:
            loaded = load_font(path, lambda i, n: self._queue.put((job, "progress", i, n)))
            self._queue.put((job, "done", loaded))
        except (OSError, ShxFormatError) as e:
            self._queue.put((job, "error", f"{path.name}: {e}"))
        except Exception as e:  # noqa: BLE001 - anything else must not leave the window waiting
            self._queue.put((job, "error", f"{path.name}: unexpected error: {e!r}"))

    def _poll(self) -> None:
        try:
            while True:
                job, kind, *data = self._queue.get_nowait()
                if job != self._job:
                    continue  # an older load: the user has picked another font since
                if kind == "progress":
                    self.status.configure(text=f"Loading ... {data[0]} of {data[1]} glyphs")
                elif kind == "done":
                    self.show_loaded(data[0])
                else:
                    # the window stays as it was: put the font picker back on the font shown
                    self.status.configure(text="")
                    self.font_choice.set(self.loaded.path.name if self.loaded is not None else "")
                    messagebox.showerror("Cannot open font", data[0], parent=self)
        except queue.Empty:
            pass
        self._poll_id = self.after(100, self._poll)

    def _pick_font(self) -> None:
        if self.folder is not None:
            self.open(self.folder / self.font_choice.get())

    def _pick_big_font(self) -> None:
        name = self.big_choice.get()
        self.big_font = None
        if name != NO_BIG_FONT and self.folder is not None:
            try:
                self.big_font = ShxFont.load(self.folder / name)
            except (OSError, ShxFormatError) as e:
                messagebox.showerror("Cannot open big font", str(e), parent=self)
                self.big_choice.set(NO_BIG_FONT)
        self._update_text_fonts()

    def show_loaded(self, loaded: LoadedFont) -> None:
        """Show a loaded font (called on the Tk thread)."""
        if loaded.path.parent != self.folder:  # another folder: its fonts and big fonts differ
            self.folder = loaded.path.parent
            self.fonts = list_fonts(self.folder)
            self.font_choice.configure(values=[p.name for p, _ in self.fonts])
            self.big_choice.configure(values=[NO_BIG_FONT] + [p.name for p, kind in self.fonts if kind == BIGFONT])
            self.big_choice.set(NO_BIG_FONT)
            self.big_font = None
        self.font_choice.set(loaded.path.name)
        self.loaded = loaded
        self.tree.delete(*self.tree.get_children())
        self._iid_by_code = {}
        for i, row in enumerate(loaded.rows):
            e = row.extents
            values = (row.shown, row.char, row.name, fmt(e.width) if e else "", fmt(e.height) if e else "",
                      fmt(row.advance), row.problems or "")
            iid = str(i)
            self.tree.insert("", "end", iid=iid, values=values)
            self._iid_by_code.setdefault(row.code, iid)
        self.facts.configure(text=font_facts(loaded))
        self.status.configure(text=f"{loaded.path.name}: {len(loaded.rows)} glyphs in {loaded.seconds:.2f} s")
        if loaded.rows:
            self.tree.selection_set("0")
            self.tree.see("0")
        self._update_text_fonts()

    def _update_text_fonts(self) -> None:
        if self.loaded is None:
            return
        if self.loaded.font.kind == BIGFONT:  # a style's main font is a shapes font or a unifont
            self.text_view.set_fonts(None, None, f"{self.loaded.path.name} is a big font: open a shapes font or "
                                                 "a unifont as the style's font, and pick the big font beside it")
            return
        names = self.loaded.path.name + (f" + {self.big_choice.get()}" if self.big_font else "")
        self.text_view.set_fonts(self.loaded.font, self.big_font, f"Style: {names}")

    # ------------------------------------------------------------------ glyphs
    def _show_selected(self) -> None:
        if self.loaded is None or not self.tree.selection():
            return
        row = self.loaded.rows[int(self.tree.selection()[0])]
        self.glyph_view.show(self.loaded.font, row.glyph)

    def go_to(self, text: str) -> None:
        if self.loaded is None:
            return
        code = parse_code(text, self.loaded.font)
        iid = self._iid_by_code.get(code) if code is not None else None
        if iid is None:
            self.status.configure(text=f"{text!r}: no such glyph in this font")
            return
        self.tree.selection_set(iid)
        self.tree.see(iid)


def main(argv: Optional[List[str]] = None) -> None:
    import sys  # pylint: disable=import-outside-toplevel
    args = sys.argv[1:] if argv is None else argv
    path = args[0] if args else _default_font()
    if os.name == "nt":  # sharp drawing on scaled displays
        try:
            import ctypes  # pylint: disable=import-outside-toplevel
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except (AttributeError, OSError):
            pass
    App(path).mainloop()


def _default_font() -> Optional[str]:
    """txt.shx from an installed AutoCAD, or None (the app ships no fonts; the user opens one)."""
    found = default_font()
    return str(found) if found else None
