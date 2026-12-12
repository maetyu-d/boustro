"""Check complete live scores, serially, on a dedicated 48 kHz BlackHole 2ch device.

Run with a Tk-enabled Python on macOS after building the app. Supply score filenames
to check a subset. The default includes the bundled catalogue and source-only showcases.
"""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import tkinter as tk
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
RESOURCES = ROOT / "dist/boustro.app/Contents/Resources"
FIXTURES = ROOT / "tests/fixtures"
sys.dont_write_bytecode = True
sys.path.insert(0, str(RESOURCES))

from boustro.editor import Editor
from boustro.files import DEMOS, EXAMPLES, SHOWCASES
from boustro.server import message, server_binary


def catalogue():
    scores = [EXAMPLES / name for _, name in DEMOS]
    scores.extend(EXAMPLES / "showcases" / name for _, name in SHOWCASES)
    shipped = {path.name for path in scores}
    scores.extend(path for path in sorted((ROOT / "examples/showcases").glob("*.json"))
                  if path.name not in shipped)
    return scores


def check(path, monitor, exercise_grid=False, switch_views=False):
    root = tk.Tk()
    ui = Editor(root, path)
    if exercise_grid:
        ui.views.select(ui.grid_view)
    elif path.name == "compass-rose.json":
        ui.views.select(ui.flows)
    callback_errors = []
    root.report_callback_exception = lambda kind, error, tb: callback_errors.append(str(error))
    root.update()
    observer = None
    try:
        binary, options = server_binary()
        with patch("boustro.server.server_binary", return_value=(binary, [*options, "-H", "BlackHole 2ch"])):
            ui.audio(True)
        server = ui.server
        observer = subprocess.Popen([monitor], stdout=subprocess.PIPE, text=True)
        if observer.stdout.readline().strip() != "Ready":
            raise RuntimeError("CoreAudio monitor failed to start")
        server.send(message("/d_recv", (FIXTURES / "boustroPlaybackPilot.scsyndef").read_bytes()))
        server.await_reply("/done", "/d_recv")
        # Run after the music group, so the pilot witnesses the same hardware callbacks.
        server.send(message("/s_new", "boustroPlaybackPilot", server.allocate(), 3, server.group))
        server.sync()
        ui.play()
        target = float(ui.e.song.end) if ui.e.song else 64
        deadline = time.monotonic() + (target + 4) * 60 / ui.e.tempo + 15
        complete = False

        changes = 0
        next_change = time.monotonic()

        def poll():
            nonlocal target, complete, changes, next_change
            if exercise_grid and time.monotonic() >= next_change:
                pane = ui.grid_layout.splits[0]
                _, y = pane.sash_coord(0)
                pane.sash_place(0, int(pane.winfo_width() * (.62 if changes % 2 else .74)), y)
                if changes % 2:
                    ui.fit_view()
                else:
                    ui.scale(1.5)
                    ui.draw()
                if switch_views:
                    tab = (ui.grid_view,ui.arrangement,ui.flows)[(changes//3)%3]
                    ui.views.select(tab)
                changes += 1
                next_change = time.monotonic() + 1
            if not ui.e.song:
                with ui.t.state_lock:
                    if ui.e.next_due() is None:
                        target = min(target, float(ui.e.now))
            complete = ui.t.audible >= target
            if complete or not ui.t.playing or time.monotonic() >= deadline:
                root.quit()
            else:
                root.after(100, poll)

        root.after(100, poll)
        root.mainloop()
        if ui.e.song or ui.e.next_due() is None:
            time.sleep(2)  # Include the final releases.
        ui.pause()
        observer.terminate()
        wave = json.loads(observer.communicate(timeout=5)[0])
        errors = [*callback_errors, *server.errors, *(h.error for h in ui.e.heads.values() if h.error)]
        passed = (complete and not errors and not ui.t.late and observer.returncode == 0
                  and wave["pilot_frames"] >= target * 60 / ui.e.tempo * 48000 - 1
                  and (not exercise_grid or changes >= 2) and wave["music_peak"] > 0 and not any(wave[k] for k in
                      ("missing_frames", "device_gaps", "phase_errors", "invalid_samples")))
        return dict(score=path.name, passed=passed, beats=target, block=server.processing_block,
                    grid_changes=changes, late_sends=ui.t.late, worst_lateness_ms=ui.t.max_lateness*1000, errors=errors, **wave)
    finally:
        if observer and observer.poll() is None:
            observer.terminate()
            observer.communicate(timeout=5)
        ui.disconnect()
        ui.audition.close()
        ui.exporter.close()
        root.destroy()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scores", nargs="*", help="Filename, e.g. false-landing.json")
    parser.add_argument("--exercise-grid", action="store_true", help="Resize the score pane and alternate zoom and Fit during playback")
    parser.add_argument("--switch-views", action="store_true", help="Cycle Grid, Arrangement and Flows while resizing during playback")
    args = parser.parse_args()
    available = {p.name: p for p in catalogue()}
    unknown = set(args.scores) - available.keys()
    if unknown:
        parser.error("Unknown score(s): " + ", ".join(sorted(unknown)))
    passed = True
    with tempfile.TemporaryDirectory() as tmp:
        monitor = Path(tmp) / "monitor"
        subprocess.run(["clang", "-O2", str(FIXTURES / "playback_monitor.c"), "-framework", "CoreAudio",
                        "-framework", "CoreFoundation", "-o", str(monitor)], check=True)
        for name in args.scores or available:
            try:
                result = check(available[name], monitor, args.exercise_grid or args.switch_views, args.switch_views)
            except Exception as error:
                result = dict(score=name, passed=False, error=str(error))
            print(json.dumps(result), flush=True)
            passed &= result["passed"]
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
