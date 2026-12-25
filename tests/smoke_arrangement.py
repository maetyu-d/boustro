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
                y=view.ruler + view.lane / 2, state=1,
            )
        )
        assert 0 not in ui.e.song.scenes["Pressure"]
        def write(text, scope="scene", enabled=True):
            view.edit_cell()
            view.scope.set(scope)
            view.change_scope()
            view.enabled.set(enabled)
            view.code.replace("1.0", "end-1c", text)
            view.update_code()

        write("set(step: 1/2)")
        view.apply_button.invoke()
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
        view.invalidate()
        view.draw()
        assert view.scope.get() == "occurrence" and view.override_button.winfo_manager()
        view.override_button.invoke()
        assert overrides() == original_count - 1
        assert "8" not in ui.e.project["song"]["timeline"][second].get("overrides", {})

        write("set(drive: 5, cutoff: 1450)", "occurrence")
        view.apply_button.invoke()
        assert overrides() == original_count
        assert "8" in ui.e.project["song"]["timeline"][second]["overrides"]
        assert "overrides" not in ui.e.project["song"]["timeline"][first]
        # Several instructions show one per line. A draft holds its cell until applied or reverted.
        write("gain(-3); set(drive: 5,\n  cutoff: 1450)\n\nset(step: 1/2)")
        view.apply_button.invoke()
        stored = ui.e.project["song"]["entryCells"]["Pressure"]["8"]
        assert stored == "gain(-3); set(drive: 5, cutoff: 1450); set(step: 1/2)", stored
        view.select(first)
        assert view.code.text().count("\n") == 2 and not view.dirty() and view.apply_button.instate(["disabled"])
        view.code.insert("end", "\nnote(")
        view.update_code()
        assert view.dirty() and view.apply_button.instate(["disabled"])
        view.select(first + 1)
        view.select_part(1)
        assert (view.index, view.part) == (first, 8) and "Apply or revert" in ui.message.get()
        ui.guard(view.duplicate)
        assert len(ui.e.song.names) == 10
        for expected in (("right", "below") if view.code_side == "below" else ("below", "right")):
            view.place_code(expected)
            root.update()
            for widget in (view.code, view.apply_button, view.play_section, *view.cell_options):
                assert widget.winfo_ismapped() and widget.winfo_rootx() + widget.winfo_width() <= view.winfo_rootx() + view.winfo_width()
            assert (view.code.winfo_rootx() > view.chart.winfo_rootx() + 200) == (expected == "right")
            assert view.dirty() and view.chart.winfo_height() > 100
        view.revert_button.invoke()
        assert not view.dirty()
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
