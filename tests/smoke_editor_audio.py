"""Invoke the macOS bundle's editor controls against its bundled sound server."""

import sys
import time
import tkinter as tk
from pathlib import Path
from tkinter import ttk

resources = Path(__file__).resolve().parents[1] / "dist/boustro.app/Contents/Resources"
sys.dont_write_bytecode = True
sys.path.insert(0, str(resources))


def main():
    from boustro.editor import Editor
    from boustro.files import DEMOS, EXAMPLES
    from boustro.catalogue import GROUPS

    root = tk.Tk()
    editor = Editor(root, EXAMPLES / DEMOS[0][1])
    toolbar = next(w for w in root.winfo_children() if isinstance(w, ttk.Frame))
    buttons = {
        b.cget("text"): b for b in toolbar.winfo_children() if isinstance(b, ttk.Button)
    }

    def wait_for_note():
        # Only score voices enter live. Keep their IDs so a short note ending
        # before the next UI update still counts once scsynth confirms its start.
        server = editor.server
        assert server and editor.t.playing, editor.message.get()
        score_nodes = set(server.live)
        deadline = time.monotonic() + editor.t.count_length * editor.t.spb + 3
        while time.monotonic() < deadline:
            root.update()
            assert editor.t.playing, editor.message.get()
            score_nodes.update(server.live)
            if not editor.t.count_length and not score_nodes.isdisjoint(server.starts):
                return
            time.sleep(0.005)
        raise AssertionError((editor.path, editor.beat.get(), editor.message.get(), server.starts))

    menu = root.nametowidget(root["menu"])
    file_menu = root.nametowidget(menu.entrycget("File", "menu"))
    examples = root.nametowidget(file_menu.entrycget("Examples", "menu"))

    def open_example(filename):
        label, index = next((label, i) for label, items in GROUPS
                            for i, example in enumerate(items) if example.path == filename)
        root.nametowidget(examples.entrycget(label, "menu")).invoke(index)

    try:
        for _, filename in DEMOS:
            open_example(filename)
            root.update()
            assert editor.path == EXAMPLES / filename
            buttons["Play"].invoke()
            wait_for_note()
            assert not editor.server.errors
            buttons["Stop"].invoke()

        open_example("copper-return.json")
        editor.arrangement.select(6)  # The second Pressure occurrence in Copper Return.
        editor.arrangement.play_section.invoke()
        assert editor.t.audible == editor.e.song.starts[6]
        assert editor.t.count_length == editor.e.song.meter
        wait_for_note()
        assert editor.e.song_index == 7 and not editor.server.errors
        buttons["Stop"].invoke()

        open_example("first-steps.json")
        editor.count_in.set(False)
        buttons["Play"].invoke()
        wait_for_note()
        process = editor.server.process
        assert str(resources.parent / "Helpers/boustroAudio.app/Contents/MacOS/scsynth") in process.args
        buttons["Pause"].invoke()
        assert not editor.t.playing and process.poll() is None
        buttons["Play"].invoke()
        assert editor.t.playing and editor.server.process is process

        # Simulate loss of this test's audio helper while the transport is active.
        process.stdin.close()
        process.wait(timeout=4)
        buttons["Play"].invoke()
        assert editor.server.process is not process and editor.t.playing
        wait_for_note()
        process = editor.server.process
    finally:
        editor.close()
    assert process.poll() is not None
    print(
        "All ten demos played scored synths after count-in. Pause/resume and audio-server recovery passed."
    )


if __name__ == "__main__":
    main()
