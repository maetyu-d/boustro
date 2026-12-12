"""Native Tk smoke test. Requires a windowing session."""

import faulthandler
from pathlib import Path
import tkinter as tk
from types import SimpleNamespace
from boustro.editor import Editor
from boustro.syntax import source

faulthandler.dump_traceback_later(20, exit=True)
root = tk.Tk()
ui = Editor(root, Path("tests/fixtures/performer-editor.json"))
errors = []


def exercise():
    try:
        split, = ui.grid_view.winfo_children()
        sash_x, _ = split.sash_coord(0)
        y = split.winfo_height() // 2
        before = [widget.winfo_width() for widget in (ui.input, ui.details, ui.canvas)]
        for event, offset in (("<ButtonPress-1>", 0), ("<B1-Motion>", -110),
                              ("<ButtonRelease-1>", -110)):
            split.event_generate(event, x=sash_x + 3 + offset, y=y)
            root.update_idletasks()
        assert ui.input.winfo_width() >= before[0] + 100
        assert ui.details.winfo_width() >= before[1] + 100
        assert ui.canvas.winfo_width() <= before[2] - 100
        inspectors = split.nametowidget(str(split.panes()[1]))
        _, sash_y = inspectors.sash_coord(0)
        initial_sizes = (ui.input.winfo_height(), ui.details.winfo_height())
        score_width = ui.canvas.winfo_width()
        for event, offset in (("<ButtonPress-1>", 0), ("<B1-Motion>", 50),
                              ("<ButtonRelease-1>", 50)):
            inspectors.event_generate(event, x=40, y=sash_y + 3 + offset)
            root.update_idletasks()
        assert ui.input.winfo_height() == initial_sizes[0] + 50
        assert ui.details.winfo_height() == initial_sizes[1] - 50
        assert ui.canvas.winfo_width() == score_width
        ui.draw()
        ox, oy = ui.origin()
        w, h = ui.size()
        ui.select(SimpleNamespace(x=ox + w / 2, y=oy + h / 2), False)
        assert ui.fit_grid and ox >= 7 and oy >= 7
        assert ox + w * ui.e.w <= ui.canvas.winfo_width() - 7
        assert oy + h * ui.e.h <= ui.canvas.winfo_height() - 7
        ui.select(SimpleNamespace(x=ox + (ui.e.w - .5) * w,
                                  y=oy + (ui.e.h - .5) * h), False)
        assert ui.sel == (ui.e.w - 1, ui.e.h - 1)
        ui.select(SimpleNamespace(x=1, y=1), False)
        assert ui.sel == (ui.e.w - 1, ui.e.h - 1)
        ui.select(SimpleNamespace(x=ox + w / 2, y=oy + h / 2), False)
        original = ui.input.get("1.0", "end-1c")
        ui.use_template("note(")
        assert ui.commit_cell.instate(["disabled"])
        assert "Syntax" in ui.draft_status.cget("text")
        ui.move((1, 0), False)
        assert ui.sel == (0, 0) and ui.input.get("1.0", "end-1c") == "note("
        ui.use_template("note([0, 2, 4])")
        assert ui.commit_cell.instate(["!disabled"]) and ui.input.tag_ranges("command")
        ui.history_key(False, draft=True)
        assert ui.input.get("1.0", "end-1c") == "note("
        ui.revert_cell.invoke()
        assert ui.input.get("1.0", "end-1c") == original and not ui.history.undo
        size = ui.size()
        ui.input.delete("1.0", "end")
        ui.input.insert("1.0", "note((t * 3) % 7, hold: 1)")
        ui.edit()
        assert ui.size() == size and "hold" in source(ui.e.grid[0, 0])
        ui.edit_menu.invoke("Undo Grid Edit")
        assert source(ui.e.grid[0, 0]) == "note(0)"
        ui.edit_menu.invoke("Redo Grid Edit")
        assert "hold" in source(ui.e.grid[0, 0])
        ui.count_in.set(False)
        ui.silent.set(True)
        ui.change_silent()
        ui.play()
        ui.t.pump()
        ui.draw()
        assert ui.sel == (0, 0)
        ui.submit([(0, 0, "note(6)")])
        assert ui.e.edits and ui.e.edits[0][0] > ui.e.now
        ui.edit_menu.invoke("Undo Grid Edit")
        assert not ui.e.edits
        ui.pause()
        ui.scale(1.5 if ui.graphics else 0.5)
        ox, oy = ui.origin()
        w, h = ui.size()
        ui.select(SimpleNamespace(x=ox + w / 2, y=oy + h / 2), False)
        assert ui.sel == (0, 0)
        ui.move((1, 0), True)
        assert ui.rect().w == 2
        ui.copy()
        ui.paste()
        ui.follow.set(True)
        ui.draw()
        assert ui.graphics.grid.property("zoom")>1 if ui.graphics else not ui.fit_grid
        ui.fit_view()
        assert ui.fit_grid and ui.size() == size
        assert ui.graphics.grid.property("zoom")==1 if ui.graphics else ui.canvas.find_withtag("grid_area")
    except Exception as e:
        errors.append(e)
    finally:
        root.destroy()


root.after(250, exercise)
root.mainloop()
if errors:
    raise errors[0]
faulthandler.cancel_dump_traceback_later()
print("Tk grid, inspector, edit queue, rectangle, zoom, follow and playback passed")
