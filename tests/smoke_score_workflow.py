"""Drive the bundled editor's five score tools, with temporary dialog destinations."""

import sys
import tempfile
import time
import tkinter as tk
import wave
from pathlib import Path
from unittest.mock import patch

resources = Path(__file__).resolve().parents[1] / "dist/boustro.app/Contents/Resources"
sys.dont_write_bytecode = True
sys.path.insert(0, str(resources))


def main():
    from boustro.editor import Editor
    from boustro.voice_browser import VoiceBrowser

    root = tk.Tk()
    root.withdraw()
    ui = Editor(root, resources / "examples/melody.json")
    menu = root.nametowidget(root.cget("menu"))

    def invoke(group, item, form=None):
        m = menu
        for title in group.split(" → "):
            m = root.nametowidget(m.entrycget(title, "menu"))
        with patch("boustro.editor.fields", return_value=form):
            m.invoke(item)

    try:
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d) / "Performance.boustro"
            invoke("File", "New Project")
            ui.submit([(0, 1, r"cell(0,0).set(\degree, t % 8)"), (1, 1, "wait(1/4)")])
            invoke(
                "Score → Playheads",
                "Add Playhead…",
                {
                    "Start X": "0",
                    "Start Y": "1",
                    "Direction": "right",
                    "Sequence": "main",
                    "Instrument": "glass",
                    "Output": "Silent",
                },
            )
            assert not ui.e.heads[1].audible
            ui.anchor = (0, 1)
            ui.sel = (1, 1)
            with patch("tkinter.simpledialog.askstring", return_value="motif"):
                invoke("Score → Regions", "Name Selected Region…")
            assert ui.e.regions["motif"].w == 2
            original = Path(__file__).resolve().parents[1] / "examples/synthdefs/boustroTone.scsyndef"
            lead = Path(d) / "lead.scsyndef"
            lead.write_bytes(original.read_bytes().replace(b"\x0bboustroTone", b"\x08userLead", 1))
            invalid = Path(d) / "invalid.scsyndef"
            invalid.write_bytes(b"bad")
            failures = []
            def audition_and_add(browser, window):
                try:
                    root.update_idletasks()
                    assert len(browser.listing.get_children()) == 2
                    assert "userLead" not in ui.e.bindings
                    assert browser.voices[int(browser.listing.selection()[0])].binding["id"] == "userLead"
                    browser.play(False)
                    assert ui.audition.future is not None, browser.status.get()
                    ui.audition.future.result(timeout=20)
                    assert "userLead" not in ui.e.bindings
                    with patch("boustro.voice_browser.fields", return_value={
                        "Binding name": "lead", "Pitch control": "freq", "Pitch mode": "scaleDegree",
                        "Lifetime": "gated", "Gate control": "gate", "Controls (alias=control)": "level=amp",
                    }):
                        browser.edit_mapping()
                    browser.add_selected()
                    assert browser.add.instate(["disabled"])
                except Exception as exc:
                    failures.append(exc)
                finally:
                    browser.cancel()

            with patch("tkinter.filedialog.askopenfilenames", return_value=(lead, original, invalid)), \
                 patch("boustro.voice_browser.messagebox.showerror") as rejected, \
                 patch.object(VoiceBrowser, "wait_window", audition_and_add):
                invoke("Instruments", "Import SynthDefs…")
            if failures:
                raise failures[0]
            assert invalid.name in rejected.call_args.args[1]
            assert "lead" in ui.e.bindings, ui.message.get()
            with patch(
                "tkinter.filedialog.asksaveasfilename", return_value=str(folder)
            ):
                invoke("File", "Save As…")
            ui.open_path(folder)
            assert ui.e.regions["motif"].w == 2 and not ui.e.heads[1].audible
            assert (folder / ui.e.bindings["lead"]["file"]).is_file()
            ui.count_in.set(False)
            ui.play()
            deadline = time.monotonic() + 30

            def pump():
                assert time.monotonic() < deadline
                ui.t.pump()
                time.sleep(0.005)

            while ui.e.now < 4:
                pump()
            invoke(
                "Phrase",
                "Capture Phrase…",
                {
                    "Playhead": "0",
                    "Start beat": "0",
                    "End beat (exclusive)": "4",
                    "Column span": "1/4",
                },
            )
            assert ui.phrase.w == 16
            for command in ("Audition Captured Phrase", "Audition Mirrored Phrase"):
                before = ui.e.counter
                invoke("Phrase", command)
                while not ui.audition.future.done():
                    pump()
                ui.audition.future.result()
                assert ui.e.counter > before
            wav = Path(d) / "performance.wav"
            with patch("tkinter.filedialog.asksaveasfilename", return_value=str(wav)):
                invoke(
                    "File",
                    "Export Stereo WAV…",
                    {
                        "Start beat": "1",
                        "End beat (exclusive)": "4",
                        "Release tail (seconds)": "0.25",
                        "Sample rate": "48000",
                    },
                )
            while not ui.exporter.future.done():
                pump()
            ui.exporter.future.result()
            with wave.open(str(wav), "rb") as f:
                assert f.getnchannels() == 2 and f.getnframes() >= 72000
                assert any(f.readframes(2000))
            print(
                "Bundled editor passed all five score workflows, including portable reopen and stereo WAV playback data."
            )
    finally:
        ui.disconnect()
        ui.audition.close()
        ui.exporter.close()
        root.destroy()


if __name__ == "__main__":
    main()
