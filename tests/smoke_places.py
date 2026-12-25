"""Name, move, mirror and rename places in the editor.

The plain run checks the Tk canvas. Add --app, after building, to check the Qt Grid
in the packaged app. Add a file name to save a picture of the Grid.
"""

import copy
import sys
import time
import tkinter as tk
from pathlib import Path
from unittest.mock import patch

APP = "--app" in sys.argv[1:]
if APP:
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "dist/boustro.app/Contents/Resources"))

from boustro.core import Engine
from boustro.editor import Editor
from boustro.files import EXAMPLES, authored_for_save


def every(item):
    for child in item.childItems():
        yield child
        yield from every(child)


def main():
    root = tk.Tk()
    ui = Editor(root, EXAMPLES / "melody.json")

    def select(a, b=None):
        ui.anchor, ui.sel = a, b or a
        ui.refresh()

    def text(pos):
        return ui.e.cell_text(pos)

    def settle():
        end = time.monotonic() + .3
        while time.monotonic() < end:
            ui.last_draw = None
            ui.draw()
            root.update()
            time.sleep(.01)

    def dialog(action, form):
        with patch("boustro.editor.fields", return_value=form) as shown:
            action()
        return shown.call_args.args

    def refused(action, words):
        try:
            action()
        except ValueError as error:
            assert words in str(error), error
        else:
            raise AssertionError("expected: " + words)

    try:
        ui.new()
        ui.submit([(0, 0, "flow(fill, 1)"), (1, 0, "fill.set(\\degree, 7)"),
                   (0, 2, "fill: note(4, step: 1/2)"), (1, 2, "note(5, step: 1/2)"), (4, 2, "spare:")])
        ui.views.select(ui.grid_view)
        select((0, 0))
        settle()
        if ui.graphics:
            grid = ui.graphics.grid
            assert (grid.property("launchX"), grid.property("launchY")) == (0, 2)

            def shown():
                return {i.property("text") for i in every(grid) if i.objectName() == "place" and i.isVisible()}
            assert shown() == {"fill", "spare"}, shown()
            assert any(i.objectName() == "dash" for i in every(grid))
        else:
            words = {ui.canvas.itemcget(i, "text") for i in ui.canvas.find_all() if ui.canvas.type(i) == "text"}
            assert {"fill", "spare"} <= words, words
            assert ui.canvas.find_withtag("flow_preview")
        for name in [n for n in sys.argv[1:] if ui.graphics]:
            if not name.startswith("--"):
                ui.graphics.views["grid"].grabWindow().save(name)

        select((0, 2), (1, 2))
        ui.cut_rectangle()
        assert "fill is still used by 2 cells" in ui.message.get(), ui.message.get()
        select((2, 3))
        ui.paste_at_cell()
        assert ui.e.places["fill"] == (2, 3) and text((2, 3)).startswith("fill: note(4"), ui.e.places
        select((4, 3))
        ui.paste_at_cell()
        assert ui.e.places["fill"] == (2, 3) and "original keeps the name fill" in ui.message.get(), ui.message.get()
        ui.reverse(False)

        select((2, 3), (3, 3))
        ui.mirror_rectangle("x")
        assert ui.e.places["fill"] == (3, 3) and text((3, 3)).startswith("fill: note(4"), ui.e.places
        ui.transform("mirror(axis: \\x)")
        assert ui.e.places["fill"] == (2, 3)
        ui.transform("randomise(\\numeric)")
        assert ui.e.places["fill"] == (2, 3)
        ui.transform("randomise(\\direction)")
        assert ui.e.places["fill"] == (2, 3)
        first = text((2, 3)).removeprefix("fill: ")
        for _ in range(6):
            ui.transform("randomise(\\cells)")
            assert text(ui.e.places["fill"]) == "fill: " + first, (first, text(ui.e.places["fill"]))
        if ui.e.places["fill"] == (3, 3):
            ui.mirror_rectangle("x")
        select((2, 3), (3, 3))
        dialog(ui.convert_row, {"Name": "riff"})
        assert text((2, 3)) == "fill: play(riff)", text((2, 3))
        ui.reverse(False)

        # Move the row while it plays: the cut waits for a later beat, and so does the paste.
        select((2, 3), (3, 3))
        with patch.object(ui, "edit_beat", return_value=ui.e.now + 2):
            ui.cut_rectangle()
            select((5, 1))
            ui.paste_at_cell()
            assert ui.e.edits and ui.e.places["fill"] == (2, 3)
        heads = []
        while ui.e.now < 8:
            ui.e.advance()
            heads += [h.error for h in ui.e.heads.values() if h.error]
        assert ui.e.places["fill"] == (5, 1) and not heads, heads
        visits = {data[:2] for _, _, kind, data in ui.e.trace if kind == "visit"}
        assert (5, 1) in visits, visits
        ui.install(Engine(authored_for_save(ui.e)))
        select((5, 1), (6, 1))
        ui.cut_rectangle()
        select((2, 3))
        ui.paste_at_cell()

        select((1, 3))
        ui.submit([(3, 0, "splitFlow([world.cell(1, 3), fill], [\\right, \\down], 1)")])
        title, *rows = dialog(ui.name_place, {"Name": "tail", rows_label(1, 3, 1): "Yes"})[1:]
        assert rows[1][0] == rows_label(1, 3, 1), rows
        assert text((1, 3)) == "tail:" and "splitFlow([tail, fill]" in text((3, 0)), text((3, 0))
        refused(ui.name_place, "This place is called tail")
        select((5, 3))
        refused(lambda: dialog(ui.name_place, {"Name": "fill"}), "already names the cell")
        for wrong in ("two words", "note", "left"):
            refused(lambda: dialog(ui.name_place, {"Name": wrong}), "")
        dialog(ui.name_place, None)
        assert (5, 3) not in ui.e.places.values()

        dialog(ui.rename_place, {"Place": "fill", "New name": "answer"})
        assert "fill" not in ui.e.places and ui.e.places["answer"] == (2, 3)
        assert text((0, 0)).startswith("flow(answer") and text((1, 0)).startswith("answer.set("), text((1, 0))
        assert "3 cells use it" in ui.message.get(), ui.message.get()
        ui.reverse(False)
        assert ui.e.places["fill"] == (2, 3) and text((0, 0)).startswith("flow(fill")

        project = copy.deepcopy(ui.e.project)
        project["cells"] = [dict(x=x, y=y, source=ui.e.cell_text((x, y))) for x, y in ui.e.grid]
        project["song"] = {"beatsPerBar": 4, "scenes": {"A": [0]}, "timeline": [{"scene": "A", "beats": 4}],
                           "entryCells": {"A": {"0": "flow(fill, sectionLength)"}}}
        ui.install(Engine(project))
        ui.views.select(ui.grid_view)
        settle()
        dialog(ui.rename_place, {"Place": "fill", "New name": "verse"})
        assert ui.e.project["song"]["entryCells"]["A"]["0"] == "flow(verse, sectionLength)"
        assert ui.e.places["verse"] == (2, 3) and "4 cells use it" in ui.message.get(), ui.message.get()
        settle()
        for view in (ui.arrangement, ui.flows, ui.grid_view):
            ui.views.select(view)
            settle()
        print("Naming, moving, mirroring and renaming places passed.")
    finally:
        with patch.object(ui, "can_leave", return_value=True):
            ui.close()


def rows_label(x, y, n):
    return f"Replace world.cell({x}, {y}) in {n} cell{'s' * (n != 1)}"


if __name__ == "__main__":
    main()
