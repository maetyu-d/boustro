"""Exercise the packaged Play button at the end of Switchback and after Stop."""

from pathlib import Path
import sys
import tkinter as tk
from tkinter import ttk

resources = Path(__file__).resolve().parents[1] / "dist/boustro.app/Contents/Resources"
sys.dont_write_bytecode = True
sys.path.insert(0, str(resources))
from boustro.editor import Editor


def main():
    root = tk.Tk()
    ui = Editor(root, resources / "examples/switchback.json")
    try:
        ui.count_in.set(False)
        ui.silent.set(True)
        ui.views.select(ui.grid_view)
        root.update()
        toolbar = next(w for w in root.winfo_children() if isinstance(w, ttk.Frame))
        play = next(b for b in toolbar.winfo_children() if isinstance(b, ttk.Button)
                    and b.cget("text") == "Play")
        play.invoke()
        assert ui.t.playing
        while ui.e.next_due() is not None:
            ui.e.advance()
        ui.t.origin -= float(ui.e.song.end + 1) * ui.t.spb
        ui.t.pump()
        ui.draw()
        assert not ui.t.playing and ui.t.audible == 128
        for _ in range(2):
            play.invoke()
            assert ui.t.playing and ui.t.audible == 0, ui.message.get()
            ui.t.pump()
            ui.draw()
            assert ui.e.history and ui.e.history[0].beat == 0
            ui.stop()
        print("Packaged Play started, replayed Switchback at End, and restarted after Stop.")
    finally:
        ui.disconnect()
        ui.audition.close()
        ui.exporter.close()
        root.destroy()


if __name__ == "__main__":
    main()
