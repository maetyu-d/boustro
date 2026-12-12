"""Invoke the packaged panic button with zero-amplitude playback and preview."""

import sys
import tkinter as tk
import time
from pathlib import Path
from tkinter import ttk

resources = Path(__file__).resolve().parents[1] / "dist/boustro.app/Contents/Resources"
sys.dont_write_bytecode = True
sys.path.insert(0, str(resources))


def main():
    from boustro.editor import Editor

    root = tk.Tk()
    root.withdraw()
    ui = Editor(root, resources / "examples/overlap.json")
    binding = ui.e.bindings["glass"]
    binding["defaults"]["amp"] = 0
    try:
        ui.count_in.set(False)
        ui.play()
        server = ui.server
        process = server.process
        preview = ui.e.event(ui.e.heads[0], "glass", 0, {"hold": 4, "amp": 0})
        ui.audition.start(
            ui.e.bindings, ui.asset_dir, ui.e.tempo, [preview], 4, port=server.port
        )
        deadline = time.monotonic() + 3
        while len(server.starts) < 4 and time.monotonic() < deadline:
            ui.t.pump()
            time.sleep(0.005)
        assert server.live and not ui.audition.future.done()
        bar = next(w for w in root.winfo_children() if isinstance(w, ttk.Frame))
        next(
            b
            for b in bar.winfo_children()
            if isinstance(b, ttk.Button) and b.cget("text") == "All Sound Off"
        ).invoke()
        assert process.poll() is not None and ui.server is None
        assert not ui.e.voices and not ui.t.playing and ui.audition.future is None
        assert ui.message.get().startswith("All sound off"), ui.message.get()
        print(
            "Panic button stopped the private server, active voices, transport and preview."
        )
    finally:
        ui.disconnect()
        ui.audition.close()
        ui.exporter.close()
        root.destroy()


if __name__ == "__main__":
    main()
