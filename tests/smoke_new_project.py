"""Exercise the bundled editor's project menus with temporary dialog destinations."""

import sys
import tempfile
import time
import tkinter as tk
from pathlib import Path
from tkinter import ttk
from unittest.mock import patch

resources = Path(__file__).resolve().parents[1] / "dist/boustro.app/Contents/Resources"
sys.dont_write_bytecode = True
sys.path.insert(0, str(resources))


def main():
    from boustro.editor import Editor

    root = tk.Tk()
    editor = Editor(root, resources / "examples/melody.json")
    menubar = root.nametowidget(root.cget("menu"))
    menu = root.nametowidget(menubar.entrycget("File", "menu"))
    toolbar = next(w for w in root.winfo_children() if isinstance(w, ttk.Frame))
    play = next(
        b
        for b in toolbar.winfo_children()
        if isinstance(b, ttk.Button) and b.cget("text") == "Play"
    )

    def hear_chord():
        play.invoke()
        assert editor.server and editor.server.ready, editor.message.get()
        deadline = time.monotonic() + 4
        while (
            time.monotonic() < deadline
            and (len(editor.e.history) < 3 or len(set(editor.server.starts) & set(editor.server.ends)) < 3)
        ):
            editor.t.pump()
            time.sleep(0.005)
        assert [(e.beat, e.degree) for e in list(editor.e.history)[:3]] == [
            (0, 0),
            (0, 2),
            (0, 4),
        ]
        assert len(set(editor.server.starts) & set(editor.server.ends)) >= 3
        editor.pause()

    try:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "My chord.boustro"
            destination = Path(tmp) / "Moved"
            destination.mkdir()
            menu.invoke("New Project")
            assert (
                editor.sel == (0, 0)
                and editor.input.get("sel.first", "sel.last") == "note(0)"
            )
            editor.input.delete("1.0", "end")
            editor.input.insert("1.0", "note([0, 2, 4])")
            hear_chord()
            with patch(
                "tkinter.filedialog.asksaveasfilename", return_value=str(folder)
            ):
                menu.invoke("Save As…")
            assert (folder / "project.json").is_file(), editor.message.get()
            with patch(
                "tkinter.filedialog.askdirectory", return_value=str(destination)
            ):
                menu.invoke("Move Project…")
            moved = destination / folder.name
            assert not folder.exists() and editor.asset_dir.resolve() == moved.resolve()
            menu.invoke("New Project")
            with patch("tkinter.filedialog.askdirectory", return_value=str(moved)):
                menu.invoke("Open Project Folder…")
            assert editor.asset_dir.resolve() == moved.resolve()
            hear_chord()
            print(
                "Created, played, saved, moved, reopened and played the three-note chord."
            )
    finally:
        editor.disconnect()
        root.destroy()


if __name__ == "__main__":
    main()
