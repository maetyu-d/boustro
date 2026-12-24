# boustro v0.1.7 — behaviour and appearance

The versioned [menu and vocabulary inventory](reference/contract.json) records the ordered menu tree on First Steps, including separators and presets, all 40 examples with their opening view, 56 function names, 26 methods, 11 reserved names, both 12-colour palettes and seven audio block sizes. Dynamic entries such as sends follow the loaded project. Consult the [language reference](../LANGUAGE.md) for grammar, ranges and execution rules and the [user guide](../README.md) for complete workflows. For a future rewrite, retain the original release tag and compare against it before updating any references.

## The instrument

A piece is simultaneously editable code and a score. Multiple playheads move independently through two-dimensional sequences. Keep authored state, evolving state, the uncommitted cell draft and what is audible now distinct. A user can hear a phrase, inspect its events, transform its structure and let another voice borrow selected attributes.

- **Editing.** Retain project and project-folder I/O, self-contained assets, new/open and save-as, authored and evolved state, tempo, resize, playhead management, sequence frames, named regions, rectangular copy/paste and transforms. Preserve undo and redo for live grid changes and separate history for captured material.
- **Time.** Preserve exact rational beats, direction changes, branching, waits, gates, ratchets, masks, groove and clock-dependent commands. Counters support periodic and random resets and ramps. Flows have an origin, cardinal direction, duration, speed curve, return address, optional path and transposition. Preserve nested, split and reversed routes and separate local clocks.
- **Composition.** Keep captured windows, event inspection, sustain/follow, conditions between voices, patterns, structural transformations, shared harmonic contexts, scales, modes, chord inversions and voicings, section variations, modulation, project functions, seeded choices, walks and Markov processes. Self-sampling records the stereo mix. Changing replay duration changes speed reciprocally. Keep explicit speed, slices and reverse reads.
- **Arrangement.** Preserve the distinction between reusable scene rules and occurrence overrides. Start a section directly, reorder, duplicate, add, remove and edit sections, edit the song and program per-part entries. Grid and arrangement share the same running engine.
- **Synthesis.** Keep acid, GutterSynth and Galdr presets, imported SynthDefs, audition, control mappings, gain, ramps and one-shot, gated and persistent node lifetimes. Keep arbitrary SuperCollider returns, send automation, hall, delay, resonator, tape, pitch and dynamics processors. Preserve spectral envelope transfer, morph, freeze and memory, classic alternating-band and FFT vocoding, compensation and wet capture.
- **Playback.** Preserve Play, Pause, Stop, All Sound Off, silent mode, default bar count-in, restart on evolved grid, restore authored grid, private helper, shared server, editable external OSC routes and CLI tracing. Private playback and stereo or captured-phrase WAV rendering have independent block choices. Preserve tails, cropped timing and alignment offsets. Keep UI work off the scheduling path.

## Visual reference

The original opens at 1080 × 640 points with an 800 × 460 minimum. Keep the compact light transport over three peer tabs, pale panel headers, dark musical surfaces, independent vertical and horizontal dividers and a bottom status line. Keep shortcuts for views 1–3, space for transport, escape for All Sound Off, arrows to move, Shift to extend, Return to edit and Command–Return to commit. A dirty draft must survive navigation attempts.

### Grid

![Original sparse score](reference/grid8x1.png)

Fit initially. Cap the fitted row at 128 points and centre short scores vertically. Keep note colour tied to pitch class using the Scriabin wheel. Part IDs have a separate stable palette across all views. Use tinted dark cells, a saturated pitch stripe, high-contrast labels, discrete ratchet marks, slide indication and a lime selection. The editor and inspector occupy the resizable right side.

![Original dense score](reference/grid33x24.png)

At narrow sizes use compact pitches and command marks. Preserve cell identity at overview scale. Keep zoom anchored to the pointer, drag selection, panning, fit, follow, moving heads and independent visibility of flow overlays. Suppress future grid writes until the audible beat.

### Arrangement

![Original timeline](reference/song8x8.png)

Keep the pinned part gutter, 58-point ruler, 30-point lanes, beat-proportional section widths, bar numbers, scene names, active lane blocks, short code captions, gold override corner, selected cell and moving position line. Double-click edits and Shift-click toggles. Retain follow and zoom.

### Flows

The original [map](../boustro/flow_monitor.py) and [route logic](../boustro/flow_view.py) show the launch picker, code preview, row and column indices, entry diamond, four headings, travelled path, current cell, curve progress and active part/end-beat table. A static preview must not pose as a live route. Do not draw false diagonals across wrap points.

## New rendering checks

The following are frames from the new renderer, taken during in-app tests. They are separate from the original reference captures.

![Metal score during a flow](metal/playing.png)

![Metal arrangement](metal/song.png)

![Metal flow map](metal/moving.png)
