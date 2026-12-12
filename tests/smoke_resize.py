"""Use the rebuilt editor's resize, save and reopen menus without starting audio."""

from pathlib import Path
import sys
import tempfile
import tkinter as tk
from unittest.mock import patch

resources = Path(__file__).resolve().parents[1] / "dist/boustro.app/Contents/Resources"
sys.dont_write_bytecode = True
sys.path.insert(0, str(resources))


def main():
    from boustro.editor import Editor

    root = tk.Tk()
    root.withdraw()
    ui = Editor(root, resources / "examples/melody.json")
    menus = root.nametowidget(root.cget("menu"))
    score = root.nametowidget(menus.entrycget("Score", "menu"))
    file = root.nametowidget(menus.entrycget("File", "menu"))

    playheads = root.nametowidget(score.entrycget("Playheads", "menu"))
    sequences = root.nametowidget(score.entrycget("Sequences", "menu"))
    regions = root.nametowidget(score.entrycget("Regions", "menu"))
    phrase = root.nametowidget(menus.entrycget("Phrase", "menu"))

    def resize(w, h):
        with patch(
            "boustro.editor.fields", return_value={"Columns": str(w), "Rows": str(h)}
        ):
            score.invoke("Resize Grid…")

    try:
        file.invoke("New Project")
        regions.invoke("Select Named Region…")
        assert "Name a region first" in ui.message.get()
        ui.e.advance()

        def edit_form(parent, title, *rows):
            values = {key: value for key, value, _ in rows}
            assert values["Start X"] == 0
            return dict(values, **{"Start X": "2", "Output": "Silent"})

        with patch("boustro.editor.fields", side_effect=edit_form):
            playheads.invoke("Edit Selected Playhead…")
        assert ui.e.heads[0].x == 2 and not ui.e.heads[0].audible
        playheads.invoke("Duplicate Selected Playhead")
        assert ui.selected.get() == "1" and not ui.e.heads[1].audible
        resize(12, 6)
        assert (ui.e.w, ui.e.h) == (12, 6), ui.message.get()
        ui.sel = ui.anchor = (10, 5)
        ui.refresh()
        ui.input.insert("1.0", "note(7)")
        resize(4, 2)
        assert "draft" in ui.message.get() and (ui.e.w, ui.e.h) == (12, 6)
        ui.edit()
        resize(4, 2)
        assert "instruction" in ui.message.get() and ui.sel == (10, 5)
        ui.edit_menu.invoke("Undo Grid Edit")
        resize(4, 2)
        assert (ui.e.w, ui.e.h) == (4, 2) and ui.sel == ui.anchor == (3, 1)
        assert not ui.history.redo
        ui.anchor, ui.sel = (1, 0), (2, 1)
        with patch("tkinter.simpledialog.askstring", return_value="motif"):
            regions.invoke("Name Selected Region…")
        ui.anchor, ui.sel = (3, 1), (2, 0)
        with patch("boustro.editor.fields", return_value=None):
            regions.invoke("Redefine Region from Selection…")
        assert ui.e.regions["motif"] == ui.e.rect(1, 0, 2, 2)
        with patch("boustro.editor.fields", return_value={"Region": "motif"}):
            regions.invoke("Redefine Region from Selection…")
        assert ui.e.regions["motif"] == ui.e.rect(2, 0, 2, 2)
        with patch("tkinter.simpledialog.askstring", return_value=None):
            sequences.invoke("Create Sequence from Selection…")
        assert set(ui.e.frames) == {"main"}
        with patch("tkinter.simpledialog.askstring", return_value="verse"):
            sequences.invoke("Create Sequence from Selection…")
        for result in (None, {"Sequence": "main"}):
            with (
                patch("boustro.editor.fields", return_value=result) as picker,
                patch.object(ui, "pause") as pause,
            ):
                playheads.invoke("Assign to Sequence…")
                assert picker.call_args.args[2] == (
                    "Sequence",
                    "main",
                    ["main", "verse"],
                )
                pause.assert_not_called()
                assert ui.e.heads[1].sequence == "main"
        with patch("boustro.editor.fields", return_value={"Sequence": "verse"}):
            playheads.invoke("Assign to Sequence…")
        assert ui.e.heads[0].sequence == "main"
        assert ui.e.heads[1].sequence == "verse"
        ui.sel = (0, 0)
        ui.submit([(2, 0, "note(7)")])
        with (
            patch("boustro.editor.fields", return_value=None) as picker,
            patch.object(ui, "pause") as pause,
        ):
            sequences.invoke("Copy Sequence to Cell…")
            assert picker.call_args.args[2:] == (
                ("Source sequence", "verse", ["main", "verse"]),
                ("New name", "", None),
                ("Destination X", 0, None),
                ("Destination Y", 0, None),
            )
            pause.assert_not_called()
        copy_form = {
            "Source sequence": "verse",
            "New name": "chorus",
            "Destination X": "0",
            "Destination Y": "0",
        }
        with (
            patch(
                "boustro.editor.fields",
                return_value=dict(copy_form, **{"Destination X": "3"}),
            ),
            patch.object(ui, "pause") as pause,
        ):
            sequences.invoke("Copy Sequence to Cell…")
            assert "chorus" not in ui.e.frames
            pause.assert_not_called()
        with patch("boustro.editor.fields", return_value=copy_form):
            sequences.invoke("Copy Sequence to Cell…")
        assert ui.e.frames["chorus"] == ui.e.rect(0, 0, 2, 2)
        assert ui.e.grid[(0, 0)] == ui.e.grid[(2, 0)]
        ui.sel, ui.anchor = (0, 1), (0, 0)
        with patch("boustro.editor.fields", return_value={"Sequence": "chorus"}):
            sequences.invoke("Redefine Sequence from Selection…")
        assert ui.e.frames["chorus"] == ui.e.rect(0, 0, 1, 2)
        ui.submit([(0, 1, "note(3)")])
        before = [ui.e.grid[(0, y)] for y in range(2)]
        ui.edit_menu.invoke("Clear Rectangle")
        assert all(ui.e.grid[(0, y)].op == "empty" for y in range(2))
        assert ui.e.grid[(2, 0)] == before[0]
        ui.edit_menu.invoke("Undo Grid Edit")
        assert [ui.e.grid[(0, y)] for y in range(2)] == before
        normal_limit = ui.e.limit
        ui.e.limit = 32
        undo_length = len(ui.history.undo)
        ui.edit_menu.invoke("Mirror Rows")
        assert "work budget" in ui.message.get()
        assert len(ui.history.undo) == undo_length and not ui.e.edits
        assert [ui.e.grid[(0, y)] for y in range(2)] == before
        ui.e.limit = normal_limit
        ui.edit_menu.invoke("Mirror Rows")
        assert [ui.e.grid[(0, y)] for y in range(2)] == before[::-1]
        assert ui.e.grid[(2, 0)] == before[0]
        ui.edit_menu.invoke("Undo Grid Edit")
        assert [ui.e.grid[(0, y)] for y in range(2)] == before
        ui.edit_menu.invoke("Select Entire Grid")
        assert ui.rect() == ui.e.rect(0, 0, 4, 2) and ui.sel == (0, 0)
        ui.anchor, ui.sel = (0, 1), (0, 0)
        ui.edit_menu.invoke("Copy Rectangle")
        ui.anchor = ui.sel = (3, 1)
        old_grid = dict(ui.e.grid)
        ui.edit_menu.invoke("Paste at Active Cell")
        assert ui.e.grid == old_grid and "outside" in ui.message.get()
        ui.anchor = ui.sel = (3, 0)
        ui.edit_menu.invoke("Paste at Active Cell")
        assert [ui.e.grid[(3, y)] for y in range(2)] == before
        ui.edit_menu.invoke("Undo Grid Edit")
        assert all(ui.e.grid[(3, y)].op == "empty" for y in range(2))
        ui.anchor, ui.sel = (0, 1), (0, 0)
        ui.refresh()
        previous_copy = ui.copied
        ui.input.insert("1.0", "draft")
        ui.edit_menu.invoke("Cut Rectangle")
        assert ui.copied is previous_copy and ui.e.grid[(0, 0)] == before[0]
        ui.refresh()
        ui.edit_menu.invoke("Cut Rectangle")
        assert all(ui.e.grid[(0, y)].op == "empty" for y in range(2))
        ui.edit_menu.invoke("Undo Grid Edit")
        assert [ui.e.grid[(0, y)] for y in range(2)] == before
        ui.anchor = ui.sel = (3, 0)
        ui.edit_menu.invoke("Paste at Active Cell")
        assert [ui.e.grid[(3, y)] for y in range(2)] == before
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d) / "Small.boustro"
            with patch(
                "tkinter.filedialog.asksaveasfilename", return_value=str(folder)
            ):
                file.invoke("Save As…")
            with patch("tkinter.filedialog.askdirectory", return_value=str(folder)):
                file.invoke("Open Project Folder…")
            assert ui.e.frames["chorus"] == ui.e.rect(0, 0, 1, 2)
            assert ui.e.grid[(0, 0)] == ui.e.grid[(2, 0)]
            assert ui.e.frames["verse"] == ui.e.rect(2, 0, 2, 2)
            assert ui.e.heads[1].sequence == "verse"
            ui.sel = ui.anchor = (0, 0)
            ui.refresh()
            ui.follow.set(True)
            with patch("boustro.editor.fields", return_value=None):
                regions.invoke("Select Named Region…")
            assert ui.follow.get() and ui.sel == (0, 0)
            with patch("boustro.editor.fields", return_value={"Region": "motif"}):
                ui.input.insert("1.0", "draft")
                regions.invoke("Select Named Region…")
                assert ui.sel == (0, 0) and ui.input.get("1.0", "1.5") == "draft"
                ui.refresh()
                regions.invoke("Select Named Region…")
            assert ui.rect() == ui.e.regions["motif"] and ui.sel == (2, 0)
            assert not ui.follow.get()
            ui.selected.set("1")
            ui.follow.set(True)
            with patch("boustro.editor.fields", return_value=None) as picker:
                sequences.invoke("Select Sequence…")
                assert picker.call_args.args[2] == (
                    "Sequence",
                    "verse",
                    ["chorus", "main", "verse"],
                )
            assert ui.rect() == ui.e.frames["verse"] and ui.follow.get()
            with patch("boustro.editor.fields", return_value={"Sequence": "chorus"}):
                ui.input.insert("1.0", "draft")
                sequences.invoke("Select Sequence…")
                assert ui.follow.get() and ui.input.get("1.0", "1.5") == "draft"
                ui.refresh()
                sequences.invoke("Select Sequence…")
            assert ui.rect() == ui.e.frames["chorus"] and ui.sel == (0, 0)
            assert not ui.follow.get() and ui.e.heads[1].sequence == "verse"
            assert ui.e.w == 4 and ui.e.h == 2 and ui.e.frames["main"].w == 4
            assert ui.e.heads[0].x == 2 and not ui.e.heads[0].audible
            assert ui.e.heads[1].x == 2 and not ui.e.heads[1].audible
            with patch("tkinter.messagebox.askyesno", return_value=False):
                playheads.invoke("Remove Selected Playhead…")
            assert set(ui.e.heads) == {0, 1}
            with patch("tkinter.messagebox.askyesno", return_value=True):
                playheads.invoke("Remove Selected Playhead…")
                assert ui.selected.get() == "0" and set(ui.e.heads) == {0}
                playheads.invoke("Remove Selected Playhead…")
            assert ui.selected.get() == "" and not ui.e.heads
            ui.draw()
            empty = Path(d) / "Empty.boustro"
            with patch("tkinter.filedialog.asksaveasfilename", return_value=str(empty)):
                file.invoke("Save As…")
            ui.open_path(empty)
            assert not ui.e.heads
            with patch(
                "boustro.editor.fields",
                return_value={
                    "Start X": "1",
                    "Start Y": "0",
                    "Direction": "left",
                    "Sequence": "main",
                    "Instrument": "glass",
                    "Output": "Silent",
                },
            ):
                playheads.invoke("Add Playhead…")
            assert (
                len(ui.e.heads) == 1 and not ui.e.heads[int(ui.selected.get())].audible
            )
            from boustro.files import load

            melody = load(resources / "examples/melody.json")
            ui.switch_project(melody, resources / "examples/melody.json")
            while melody.now < 1:
                melody.advance()
            with patch(
                "boustro.editor.fields",
                return_value={
                    "Playhead": "0",
                    "Start beat": "0",
                    "End beat (exclusive)": "1",
                    "Column span": "1/4",
                },
            ):
                phrase.invoke("Capture Phrase…")
            original = ui.phrase
            form = {
                "First column (zero-based)": "1",
                "End column (exclusive)": "4",
                "Column order": "Reverse",
                "Copies": "2",
            }
            with patch("boustro.editor.fields", return_value=dict(form, Copies="0")):
                phrase.invoke("Edit Captured Phrase…")
            assert ui.phrase is original
            with patch("boustro.editor.fields", return_value=form):
                phrase.invoke("Edit Captured Phrase…")
            assert ui.phrase.w == 6
            variation = ui.phrase
            phrase.invoke("Undo Phrase Edit")
            assert ui.phrase is original
            phrase.invoke("Redo Phrase Edit")
            assert ui.phrase is variation
            wav = Path(d) / "Variation.wav"
            with (
                patch(
                    "boustro.editor.fields",
                    return_value={
                        "Release tail (seconds)": "0.1",
                        "Sample rate": "48000",
                    },
                ),
                patch("tkinter.filedialog.asksaveasfilename", return_value=str(wav)),
            ):
                phrase.invoke("Export Captured Phrase as WAV…")
            ui.exporter.future.result(timeout=30)
            import wave

            with wave.open(str(wav), "rb") as audio:
                assert audio.getnchannels() == 2 and audio.getframerate() == 48000
                assert audio.getnframes() >= 36000 and any(audio.readframes(36000))
            phrase_folder = Path(d) / "Captured.boustro"
            with patch(
                "tkinter.filedialog.asksaveasfilename", return_value=str(phrase_folder)
            ):
                phrase.invoke("Save Captured Phrase as Project…")
            exported = load(phrase_folder / "project.json")
            assert [exported.advance()[0].degree for _ in range(6)] == [
                3,
                2,
                1,
                3,
                2,
                1,
            ]
            phrase.invoke("Restore Original Capture")
            assert ui.phrase is original
            phrase.invoke("Undo Phrase Edit")
            assert ui.phrase is variation
            phrase.invoke("Redo Phrase Edit")
            assert ui.phrase is original
            assert ui.e is melody
            ui.draw()
            assert ui.server is None
            assert ui.graphics.grid.property("cols")==ui.e.w if ui.graphics and ui.graphics.active=="grid" else ui.canvas.find_all()
        print(
            "Packaged resize menus passed: expand, protect draft and code, shrink, save and reopen."
        )
    finally:
        ui.disconnect()
        ui.audition.close()
        ui.exporter.close()
        root.destroy()


if __name__ == "__main__":
    main()
