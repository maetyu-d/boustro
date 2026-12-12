# boustro Grid

Open `dist/boustro Grid.app` on an Apple Silicon Mac running macOS 12 or later. The score menu selects Borrowed Seconds, Black Tie Optional or False Landing. Scroll or pinch over a cell to zoom, drag to pan, or choose Fit. Drag the inspector divider to resize the score.

Press Play for the score's normal count-in. The numbered markers identify playheads. A flow leaves a coloured route and six dots spaced one eighth of a beat apart. Larger gaps between dots show faster movement. Selecting a cell reveals its source. Apply cell uses the editor’s validated edit queue during playback. Applied changes last for this session and survive restarting or switching pieces. The full boustro editor handles project files and arrangement editing.

## Building the separate app

Use the project’s macOS build environment and start with a current `dist/boustro.app`. From the repository root run:

```sh
python3 -m pip download --only-binary=:all: --dest build/quick-wheels PySide6-Essentials==6.8.3
python3 scripts/build_quick_grid.py
```

The build extracts the arm64 slice of the required Qt libraries, includes the Cocoa platform plug-in and QML imports, and signs the app locally. It reuses the bundled Python runtime, boustro sequencer, instruments and supervised audio server. The zip is written to `dist/boustro-Grid-macOS-arm64.zip`.

## Playback and graphics checks

With the project's arm64 Python 3.12 and a dedicated BlackHole 2ch device set to 48 kHz, run the following from the repository root:

```sh
caffeinate -i python3 -m tests.smoke_quick_grid 2
```

Score indices 0, 1 and 2 select Borrowed Seconds, Black Tie Optional and False Landing respectively. An optional `--beats` value limits a run. The check loads the packaged QML and bindings, requires the Metal backend, then resizes, zooms and submits a live edit during playback. It reports frame-swap signal delivery intervals, average FPS, late sends and independent CoreAudio continuity measurements in `build/quick-grid-check`. The timing probe uses the GUI event queue so it never holds the render thread waiting for Python.
