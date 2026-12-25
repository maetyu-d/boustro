"""Convert a row and use a phrase cell through the bundled editor's Phrase menu."""

import sys
import time
import tkinter as tk
from pathlib import Path
from unittest.mock import patch

resources = Path(__file__).resolve().parents[1] / "dist/boustro.app/Contents/Resources"
sys.dont_write_bytecode = True
sys.path.insert(0, str(resources))


def main():
    from boustro.editor import Editor
    from boustro.core import EMPTY, source

    root = tk.Tk()
    ui = Editor(root, resources / "examples/melody.json")
    menu = root.nametowidget(root.cget("menu"))
    phrase_menu = root.nametowidget(menu.entrycget("Phrase", "menu"))

    def invoke(item, form=None):
        with patch("boustro.editor.fields", return_value=form) as dialog:
            phrase_menu.invoke(item)
        return dialog

    try:
        invoke("Audition Phrase")
        assert "Select a phrase cell" in ui.message.get()
        ui.new()
        row = ["note(60, step: 1/4)", "rest(1/4)", "note(64, step: 1/2)"]
        ui.submit([(x, 0, text) for x, text in enumerate(row)])
        before = [source(ui.e.grid[x, 0]) for x in range(3)]
        ui.anchor, ui.sel = (0, 0), (2, 0)
        invoke("Convert Row to Phrase…")  # Cancelled
        assert [source(ui.e.grid[x, 0]) for x in range(3)] == before and "Name" in str(invoke("Convert Row to Phrase…").call_args)
        invoke("Convert Row to Phrase…", {"Name": "riff"})
        assert source(ui.e.grid[0, 0]) == "play(riff)", ui.message.get()
        assert source(ui.e.grid[1, 0]).startswith("def riff = phrase(") and source(ui.e.grid.get((2, 0), EMPTY)) == ""
        ui.reverse(False)
        assert [source(ui.e.grid[x, 0]) for x in range(3)] == before
        ui.reverse(True)
        for cell in ((0, 0), (1, 0)):
            ui.sel = ui.anchor = cell
            assert ui.current_phrase()[1].span * ui.current_phrase()[1].w == 1
            with patch("boustro.editor.show_phrase_events") as shown:
                invoke("Inspect Phrase Events…")
            assert len(shown.call_args.args[1].strokes()) == 2
        for item in ("Audition Phrase", "Audition Mirrored Phrase"):
            invoke(item)
            assert ui.audition.future is not None and "riff" in ui.message.get(), ui.message.get()
            ui.audition.future.result(timeout=25)
        ui.draw()
        end = time.monotonic() + .3
        while time.monotonic() < end:
            root.update()
            time.sleep(.01)
        print("Convert row, undo, inspect and audition passed on phrase cells.")
    finally:
        ui.disconnect()
        root.destroy()


if __name__ == "__main__":
    main()
