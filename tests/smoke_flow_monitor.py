"""Exercise the separate Flows tab in the packaged editor, using silent transport."""
import sys
import tkinter as tk
from fractions import Fraction
from pathlib import Path

resources = Path(__file__).resolve().parents[1] / "dist/boustro.app/Contents/Resources"
sys.dont_write_bytecode = True
sys.path.insert(0, str(resources))
from boustro.editor import Editor
from boustro.files import EXAMPLES, load


def main():
    root = tk.Tk()
    errors = []
    root.report_callback_exception = lambda typ, err, tb: errors.append(err)
    ui = Editor(root, EXAMPLES / "first-steps.json")
    monitor = ui.flows
    canvas = monitor.canvas
    try:
        root.update()
        bar = root.nametowidget(root.cget("menu"))
        file = bar.nametowidget(bar.entrycget("File", "menu"))
        examples = file.nametowidget(file.entrycget("Examples", "menu"))
        examples = root.nametowidget(examples.entrycget("Routing and flows", "menu"))
        examples.invoke("Compass Rose · Four-way flows")
        root.update()
        assert ui.views.select() == str(monitor) and len(monitor.calls) == 8
        assert len(canvas.find_withtag("flow_preview")) > 0
        monitor.picker.current(1)
        monitor.draw()
        assert "down" in monitor.code.cget("text")
        ui.show_flows.set(False)
        ui.silent.set(True)
        ui.play()
        ui.t.pump()
        monitor.draw()
        assert ui.t.count_number and not canvas.find_withtag("flow_live")
        transport = ui.t
        ui.views.select(ui.grid_view)
        root.update()
        ui.use_template("rest(3)")
        view = bar.nametowidget(bar.entrycget("View", "menu"))
        for tab in ("Arrangement", "Flows"):
            view.invoke(tab)
            root.update()
            assert ui.t is transport and ui.t.playing and ui.input.get("1.0", "end-1c") == "rest(3)"
        ui.pause()
        ui.refresh()
        # Advance the actual scheduler ahead of the displayed beat, as in live playback.
        for n, arrow in enumerate(("→", "↓", "←", "↑", "↓", "→", "↑", "←")):
            beat = n*4
            while ui.e.next_due() <= beat:
                ui.e.advance()
            if n:
                ui.t.audible = beat - .01
                monitor.draw()
                assert monitor.live_rows[0][2].startswith(previous)
            ui.t.audible = beat
            monitor.draw()
            assert monitor.live_rows[0][2].startswith(arrow)
            assert monitor.live_rows[0][3] == str(beat+4)
            assert canvas.find_withtag("flow_current_cell")
            previous = arrow
        ui.e.edit([(7, 0, "rest(1)")], Fraction(30))
        while ui.e.next_due() <= 30:
            ui.e.advance()
        ui.t.audible = 29.95
        monitor.draw()
        assert len(monitor.calls) == 8
        ui.t.audible = 30
        monitor.draw()
        assert len(monitor.calls) == 7
        ui.stop()
        monitor.draw()
        assert not canvas.find_withtag("flow_live") and not monitor.live_rows
        ui.switch_project(load(EXAMPLES / "first-steps.json"),
                          EXAMPLES / "first-steps.json")
        view.invoke("Flows")
        root.update()
        assert not monitor.calls and monitor.picker.instate(("disabled",))
        assert not errors, errors
    finally:
        root.destroy()


if __name__ == "__main__":
    main()
    print("Packaged Flows tab passed all eight launches, audible lookahead, draft, count-in, edits and stop.")
