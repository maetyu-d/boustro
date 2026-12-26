"""Start a piece through the real menus: starters, Add Part, Undo, Save and Make Song."""

import tempfile
import tkinter as tk
from pathlib import Path
from unittest.mock import patch

from boustro.editor import Editor
from boustro.files import EXAMPLES, authored_for_save, load
from boustro.form import FORM
from boustro.voice_browser import VoiceBrowser

root = tk.Tk()
ui = Editor(root, EXAMPLES / "first-steps.json")
ui.silent.set(True)
bar = root.nametowidget(root.cget("menu"))
file_menu, score_menu = (root.nametowidget(bar.entrycget(n, "menu")) for n in ("File", "Score"))
starters = root.nametowidget(file_menu.entrycget("New from Starter", "menu"))


def settle(ms=400):
    done = tk.BooleanVar(root)
    root.after(ms, lambda: done.set(True))
    root.wait_variable(done)
    root.update()


def cells():
    return {(c["x"], c["y"]): c["source"] for c in authored_for_save(ui.e)["cells"] if c["source"]}


def browse(names):
    """Add each voice from one visit to the browser."""
    reports = []

    def act():
        browser = next(w for w in root.winfo_children() if isinstance(w, VoiceBrowser))
        try:
            for name in names:
                browser.query.set(name)
                browser.part.invoke()
                reports.append(browser.status.get())
        finally:
            browser.cancel()

    root.after(200, act)
    score_menu.invoke("Add Part…")
    return reports


try:
    for index in range(starters.index("end") + 1):
        starters.invoke(index)
        settle()
        assert ui.path is None and len(ui.e.heads) >= 3, ui.message.get()
        assert authored_for_save(ui.e) == ui.saved_project
        ui.play()
        settle(300)
        assert ui.t.playing, ui.message.get()
        ui.pause()

    file_menu.invoke("New Project")
    empty = cells()
    ui.submit([(1, 0, "note(4)")])
    edited = cells()
    reports = browse(["kick309", "snare309", "galdrTundraBass"])
    assert reports == [f"Added {n} on row {y} · press Play to hear it" for y, n in
                       enumerate(("kick309", "snare309", "galdrTundraBass"), 1)], reports
    assert ui.selected.get() == "3" and ui.sel == (0, 3) and len(ui.e.heads) == 4
    settle()
    full = cells()

    with tempfile.TemporaryDirectory() as tmp:
        with patch("tkinter.filedialog.asksaveasfilename", return_value=str(Path(tmp) / "Mine.boustro")):
            file_menu.invoke("Save As…")
        for _ in range(3):
            ui.guard(lambda: ui.reverse(False))
        assert cells() == edited, ui.message.get()
        assert list(ui.e.heads) == [0] and list(ui.e.bindings) == ["glass"]
        ui.guard(lambda: ui.reverse(False))
        assert cells() == empty, ui.message.get()
        for _ in range(4):
            ui.guard(lambda: ui.reverse(True))
        assert cells() == full and len(ui.e.heads) == 4, ui.message.get()
        file_menu.invoke("Save")
        saved = load(Path(tmp) / "Mine.boustro/project.json").project
        for binding in saved["bindings"]:
            assert not Path(binding["file"]).is_absolute()
            assert (Path(tmp) / "Mine.boustro" / binding["file"]).is_file(), binding["file"]

        ui.arrange_song()
        settle()
        assert ui.arrangement.make_song.winfo_ismapped()
        lengths = {"Beats per bar": "4", **{f"{name} (bars)": str(n) for name, n in FORM}}
        with patch("boustro.editor.fields", return_value=dict(lengths)):
            ui.arrangement.make_song.invoke()
        settle()
        assert ui.e.song and ui.e.song.names == ["Intro", "Main", "Break", "Main", "Outro"], ui.message.get()
        assert not ui.arrangement.make_song.winfo_ismapped()
        score_menu.invoke("Make Song from Grid…")
        assert "already has" in ui.message.get()
        ui.guard(lambda: ui.reverse(False))
        settle()
        assert ui.e.song is None and ui.arrangement.make_song.winfo_ismapped(), ui.message.get()
        ui.guard(lambda: ui.reverse(True))
        assert ui.e.song.end == 112
        browse(["hat"])
        assert all(4 in ui.e.song.parts(i) for i in range(5)), ui.message.get()
    print("Starters, parts, undo, saving and Make Song passed.")
finally:
    ui.disconnect()
    root.destroy()
