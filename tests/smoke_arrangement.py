"""Exercise the two main workspaces using the packaged editor, with silent transport."""

from pathlib import Path
import sys
import tempfile
import tkinter as tk
from unittest.mock import patch
from types import SimpleNamespace

resources = Path(__file__).resolve().parents[1] / "dist/boustro.app/Contents/Resources"
sys.dont_write_bytecode = True
sys.path.insert(0, str(resources))
from boustro.arranger import EntryCellDialog
from boustro.editor import Editor
from boustro.files import load


def main():
    root = tk.Tk()
    ui = Editor(root, resources / "examples/copper-return.json")
    try:
        root.update()
        view = ui.arrangement
        assert ui.views.select() == str(view)
        assert len(view.edges) == 11 and len(view.parts) == 11
        ui.silent.set(True)
        ui.play()
        transport = ui.t
        ui.views.select(ui.grid_view)
        root.update()
        ui.input.insert("1.0", "draft")
        ui.arrange_song()
        root.update()
        assert (
            transport is ui.t and ui.t.playing and ui.input.get("1.0", "1.5") == "draft"
        )
        assert ui.server is None
        ui.pause()
        ui.refresh()
        first = ui.e.song.names.index("Pressure")
        view.select(first)
        view.click(
            SimpleNamespace(
                x=(view.edges[first] + view.edges[first + 1]) / 2
                - view.chart.canvasx(0),
                y=72, state=1,
            )
        )
        assert 0 not in ui.e.song.scenes["Pressure"]
        with patch("boustro.arranger.EntryCellDialog") as dialog:
            dialog.return_value.result = "scene", True, "set(step: 1/2)"
            view.edit_cell()
        assert ui.e.project["song"]["entryCells"]["Pressure"]["0"] == "set(step: 1/2)"
        second = len(ui.e.song.names) - 1 - ui.e.song.names[::-1].index("Pressure")
        view.select(second)
        view.play_section.invoke()
        assert ui.t.playing and ui.t.count_length == ui.e.song.meter, ui.message.get()
        assert ui.t.audible == ui.e.song.starts[second] and ui.e.song_index == second
        ui.pause()
        ui.count_in.set(False)
        view.play_section.invoke()
        assert ui.t.playing and ui.t.count_length == 0
        assert ui.t.audible == ui.e.song.starts[second]
        ui.pause()
        def overrides():
            if ui.graphics:
                return sum(cell["override"] for section in ui.graphics.song.property("sections")
                           for cell in section["cells"])
            return len(view.chart.find_withtag("occurrence_override"))

        view.part = 8
        original_count = overrides()
        assert original_count > 0
        def operate(command):
            dialog, = (child for child in view.winfo_children() if isinstance(child, EntryCellDialog))
            try:
                command(dialog)
            finally:
                if dialog.winfo_exists():
                    dialog.cancel()

        root.after(80, lambda: operate(lambda dialog: dialog.revert()))
        view.edit_cell()
        assert overrides() == original_count - 1
        assert "8" not in ui.e.project["song"]["timeline"][second].get("overrides", {})

        def set_override(dialog):
            dialog.scope.set("occurrence")
            dialog.switch_scope()
            dialog.box.delete("1.0", "end")
            dialog.box.insert("1.0", "set(drive: 5, cutoff: 1450)")
            dialog.ok()

        root.after(80, lambda: operate(set_override))
        view.edit_cell()
        assert overrides() == original_count
        assert "8" in ui.e.project["song"]["timeline"][second]["overrides"]
        assert "overrides" not in ui.e.project["song"]["timeline"][first]
        view.select(first)
        view.duplicate()
        assert ui.e.song.names[first : first + 2] == ["Pressure", "Pressure"]
        view.move(1)
        assert ui.e.song.names[first + 2] == "Pressure"
        view.remove()
        assert len(ui.e.song.names) == 10
        with patch(
            "boustro.dialogs.fields", return_value={"Scene": "Pressure", "Bars": "3/2"}
        ):
            view.edit_section()
        assert ui.e.project["song"]["timeline"][view.index]["beats"] == "6"
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "Edited.boustro"
            with patch(
                "tkinter.filedialog.asksaveasfilename", return_value=str(folder)
            ):
                ui.save_as()
            assert load(folder / "project.json").project["song"] == ui.e.project["song"]
        ui.new()
        ui.arrange_song()
        root.update()
        assert view.play_section.instate(["disabled"])
        with patch(
            "boustro.dialogs.fields",
            return_value={"Scene name (new or existing)": "Opening", "Bars": "2"},
        ):
            view.add_section()
        assert ui.e.song.names == ["Opening"] and ui.e.song.end == 8
        print(
            "Main-window views, silent playback, section editing and persistence passed"
        )
    finally:
        ui.disconnect()
        ui.audition.close()
        ui.exporter.close()
        root.destroy()


if __name__ == "__main__":
    main()
