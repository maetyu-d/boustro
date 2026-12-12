"""Exercise local grid preferences across native editor windows without audio."""

from pathlib import Path
import tempfile
import tkinter as tk
from unittest.mock import patch

from boustro.editor import Editor
from boustro.files import EXAMPLES


def open_grid(size):
    root = tk.Tk()
    editor = Editor(root, Path("tests/fixtures/performer-editor.json"))
    root.geometry(size)
    settled = tk.BooleanVar(root)
    root.after(250, lambda: settled.set(True))
    root.wait_variable(settled)
    root.update()
    return root, editor


def drag(root, pane, axis, distance):
    pos = [pane.winfo_width() // 2, pane.winfo_height() // 2]
    pos[axis] = pane.sash_coord(0)[axis] + 3
    pane.event_generate("<ButtonPress-1>", x=pos[0], y=pos[1])
    root.update_idletasks()
    pos[axis] += distance
    for event in ("<B1-Motion>", "<ButtonRelease-1>"):
        pane.event_generate(event, x=pos[0], y=pos[1])
        root.update_idletasks()


def positions(layout):
    return [p.sash_coord(0)[i] for i, p in enumerate(layout.splits)]


with tempfile.TemporaryDirectory() as tmp, patch(
    "boustro.layout.preference_path", return_value=Path(tmp) / "layout.json"
):
    root, ui = open_grid("1080x640")
    layout = ui.grid_layout
    original = positions(layout)
    drag(root, layout.splits[0], 0, -105)
    drag(root, layout.splits[1], 1, 65)
    saved = positions(layout)
    assert saved == [original[0] - 105, original[1] + 65], (saved, original)
    ratios = [v / layout.extent(i) for i, v in enumerate(saved)]
    ui.arrange_song()
    root.update()
    ui.views.select(ui.grid_view)
    root.update()
    assert positions(layout) == saved
    ui.arrange_song()
    root.update()
    ui.close()
    assert layout.path.exists()

    root, ui = open_grid("800x460")
    layout = ui.grid_layout
    expected = [round(r * layout.extent(i)) for i, r in enumerate(ratios)]
    assert positions(layout) == expected, (positions(layout), expected, ratios, layout.ratios, layout.extent(0))
    assert ui.commit_cell.winfo_ismapped() and ui.picker.winfo_ismapped()
    ui.draw()
    _, _, right, bottom = ui.canvas.coords("grid_area")
    assert right <= ui.canvas.winfo_width() and bottom <= ui.canvas.winfo_height()
    menu = root.nametowidget(root.cget("menu"))
    view = root.nametowidget(menu.entrycget("View", "menu"))
    view.invoke("Reset Grid Layout")
    root.update()
    defaults = positions(layout)
    assert defaults != expected
    ui.close()
    assert not layout.path.exists()
    root, ui = open_grid("800x460")
    assert positions(ui.grid_layout) == defaults
    ui.open_path(EXAMPLES / "showcases/black-tie-optional.json")
    root.geometry("1080x640")
    root.update()
    ui.views.select(ui.grid_view)
    root.update()
    ui.fit_view()
    w, h = ui.size()
    assert 14 <= w < 28 and h >= 12, (w, h)
    c = ui.canvas
    labels = {c.itemcget(i, "text") for i in c.find_withtag("score_label")}
    assert {"Set", "–", "♪"} <= labels, labels
    assert len(c.find_withtag("score_label")) == len(ui.e.grid)
    assert len(c.find_withtag("grid_division")) == ui.e.w + ui.e.h - 2
    ox, oy = ui.origin()
    c.event_generate("<Button-1>", x=round(ox + 32.5*w), y=round(oy + 23.5*h))
    assert ui.sel == (32, 23)
    ui.scale(2)
    ui.draw()
    assert c.find_withtag("score_label") and not c.find_withtag("grid_division")
    ui.fit_view()
    assert c.find_withtag("grid_division")
    ui.close()
print("Grid layout round trip, smaller window, tab switching and menu reset passed")
