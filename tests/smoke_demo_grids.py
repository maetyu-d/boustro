"""Verify the fitted Grid for the entire catalogue.

The plain run checks the Tk canvas. Add --app, after building, to check the Qt Grid
in the packaged app. Cells too small for a label must still show in colour.
"""
from pathlib import Path
import sys
import time
import tempfile
import tkinter as tk
from unittest.mock import patch

APP = "--app" in sys.argv[1:]
if APP:
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "dist/boustro.app/Contents/Resources"))

from boustro.editor import Editor
from boustro.files import DEMOS, EXAMPLES, SHOWCASES


def check_picture(ui, expected, context):
    """The painted overview must colour every written cell and leave the rest dark."""
    image = ui.graphics.overview.image
    side = image.width() // ui.e.w
    assert (image.width(), image.height()) == (ui.e.w * side, ui.e.h * side), context
    empty = "#121719"
    painted = {x + y * ui.e.w for y in range(ui.e.h) for x in range(ui.e.w)
               if image.pixelColor(x * side, y * side).name() != empty}
    assert painted == expected, (context, len(expected - painted), len(painted - expected))


def check_fit(ui, context):
    ui.draw()
    canvas = ui.canvas
    if ui.graphics:
        root = ui.graphics.grid
        assert root.property("zoom")==1 and root.property("cols")==ui.e.w and root.property("rows")==ui.e.h, context
        ui.root.lift()
        end=time.monotonic()+2
        while not ui.graphics.views["grid"].isExposed() and time.monotonic()<end:
            ui.root.update()
            ui.graphics.pump()
            time.sleep(.003)
        view=ui.graphics.views["grid"]
        assert view.isVisible() and view.width()>0 and view.height()>0, (context,ui.graphics.active,view.geometry())
        assert not view.grabWindow().isNull(), context
        def children(item):
            for child in item.childItems():
                yield child
                yield from children(child)
        tiles=[item for item in children(root) if item.metaObject().indexOfProperty("filled")>=0]
        expected={x+y*ui.e.w for (x,y),node in ui.e.grid.items() if node.op!="empty"}
        actual = {t.property("idx") for t in tiles if t.property("filled")}
        if root.property("overview"):
            assert root.property("picture"), context
            check_picture(ui, expected, context)
        if root.property("sparse") and root.property("overview"):
            assert not any(t.isVisible() for t in tiles), context
        elif root.property("sparse"):
            # The overview draws one real cell per occupied screen bucket.
            _, bounds, dx, dy = ui.graphics.viewport
            assert bounds == (0, 0, ui.e.w, ui.e.h), context
            def buckets(indices):
                return {(i % ui.e.w // dx, i // ui.e.w // dy) for i in indices}
            assert actual <= expected, context
            assert buckets(actual) == buckets(expected), context
            assert len(actual) == len(buckets(actual)), context
        else:
            assert actual == expected, context
        for tile in tiles:
            if tile.property("filled"):
                assert tile.property("caption") and tile.property("mark"), (context,tile.property("idx"))
        return
    ox, oy, right, bottom = canvas.coords("grid_area")
    assert 0 <= ox < right <= canvas.winfo_width() and 0 <= oy < bottom <= canvas.winfo_height(), context
    w, h = ui.size()
    expected = {p for p, node in ui.e.grid.items() if node.op != "empty"}
    if min(w, h) < 5:
        # No text fits here, so each written cell is a plain block of colour.
        assert not canvas.find_withtag("score_label"), context
        blocks = {tuple(round(v) for v in canvas.coords(i)[:2]) for i in canvas.find_all()
                  if canvas.type(i) == "rectangle" and "grid_area" not in canvas.gettags(i)
                  and canvas.itemcget(i, "fill") not in ("", "#f4f7f8")}
        missing = [p for p in expected if (round(ox + p[0] * w), round(oy + p[1] * h)) not in blocks]
        assert not missing, (context, len(missing), missing[:4])
        return
    found = set()
    for item in canvas.find_withtag("score_label"):
        x, y = canvas.coords(item)
        cell = int((x - ox) // w), int((y - oy) // h)
        assert canvas.itemcget(item, "text").strip() not in ("", "…"), (context, cell)
        found.add(cell)
    assert found == expected, (context, len(expected - found), len(found - expected))
    if w < 28 or h < 12:
        expected_lines = (ui.e.w - 1 if w >= 6 else 0) + (ui.e.h - 1 if h >= 6 else 0)
        assert len(canvas.find_withtag("grid_division")) == expected_lines, context
    else:
        outlined = sum(canvas.itemcget(i, "outline") == "#d9e1e2"
                       for i in canvas.find_all() if canvas.type(i) == "rectangle")
        assert outlined == ui.e.w * ui.e.h, context


def main():
    bundled = {EXAMPLES / filename for _, filename in DEMOS}
    bundled.update(EXAMPLES / "showcases" / filename for _, filename in SHOWCASES)
    paths = sorted(bundled | set(EXAMPLES.glob("*.json")) | set((EXAMPLES / "showcases").glob("*.json")))
    with tempfile.TemporaryDirectory() as tmp, patch(
        "boustro.layout.preference_path", return_value=Path(tmp) / "layout.json"
    ):
        root = tk.Tk()
        ui = Editor(root, paths[0])
        assert not APP or ui.graphics, "The packaged Qt Grid did not load"
        try:
            for size in ("1080x640", "800x460"):
                root.geometry(size)
                for path in paths:
                    ui.open_path(path, view=ui.grid_view)
                    root.update()
                    ui.fit_view()
                    root.update_idletasks()
                    check_fit(ui, (path.name, size, "open"))
                    # Replay the opening deterministically, including any cell writes.
                    while ui.e.next_due() is not None and ui.e.next_due() <= 16:
                        ui.e.advance()
                    ui.t.audible = 16
                    check_fit(ui, (path.name, size, "beat 16"))
                    w, h = ui.size()
                    ox, oy = ui.origin()
                    if ui.graphics:
                        ui.graphics.cell(ui.e.w-1,ui.e.h-1,False)
                        ui.graphics.pump()
                    else:
                        ui.canvas.event_generate("<Button-1>", x=round(ox + (ui.e.w - .5)*w),
                                                 y=round(oy + (ui.e.h - .5)*h))
                    assert ui.sel == (ui.e.w - 1, ui.e.h - 1), (path.name, size)
        finally:
            ui.close()
    print(f"{len(paths)} scores ({len(bundled)} bundled) passed both window sizes, at opening and beat 16.")


if __name__ == "__main__":
    main()
