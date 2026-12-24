# Native playback checks

These are opening excerpts collected across development builds. Each row shows one successful run. The meter reads both channels inside the server and replaces the signal with silence before speaker output. Peaks are linear amplitudes. Node counts include routing and effect nodes. The late counter measures dispatch against the scheduled time. These checks do not measure hardware output latency or guarantee uninterrupted full-length playback.

## Authoring and language checks

The advanced C++ tests cover eight pitch mappings, fractional shifts, two addressed edits on the same target, seeded shuffle, smooth modulation and cancellation, an interleaved patch with rollback on overflow, and chained phrase edits. The seven additional score comparisons check 224 events in each mode against the original application. The expanded relationship comparison checks 456 events in each mode, including 36 in the reharmonisation fixture. The 40-score rolling comparison still matches 53,865 notes.

The native phrase test captures seven notes from First Steps, reverses the first four columns, repeats the result twice and checks undo and redo. It recompiles the generated score and checks degree, onset, frequency and controls. It also checks the audition plan and renders a non-silent stereo 48 kHz 24-bit WAV. The live test checks at least 21 retained notes over three scheduling boundaries in First Steps.

The stock test also exercises sequence and region naming, overlapping sequence copy, undo, control defaults and preset assignment, editing a selection and saving and reopening an authored JSON file. Every stock binding is tested with the pitches and rhythm of the First Steps opening bar, followed by an offline single-note render.

## Stock effects and section timing

Run `bash iplug/native.sh --test-stock` to check grid resizing, playhead creation, undo and redo, and the stock library. All 42 voice previews produced measurable PCM. All 11 returns rendered and their control names matched the compiled SynthDefs. The delay test measured the echo at 500 ms at 90 BPM and silence in the former 375 ms window. A second test used 12 sends and changed the delay time on only one return. That echo arrived at 333 ms, with the other 11 at 500 ms.

The offline catalogue run completed all 40 examples before the section clock change. After that change the rolling comparator matched all 53,865 reference notes and the nine relationship fixtures matched 420 events in each evaluation mode. The boundary fixture stops an onset listener eight beats into a 32-beat wait. First Steps, First Reverb, Three Speeds and the Answer Line study were rendered again. Stereo 48 kHz 24-bit export passed on First Steps.

## Continuous playback build

First Steps and Cover Charge were stressed for 18 seconds each with simultaneous window resizing, divider changes, view switching, zoom and four cell edits. First Steps crossed three scheduling boundaries. Acid Circuit, Bell Siphon and False Landing were also rechecked on this build. The remaining rows below are earlier observations.

The accelerated test generated 1,000 eight-beat windows at 137 BPM with 8,960 scheduled notes and one count-in. This represents 58.39 minutes of score time. A separate C++ test compared 1,067 successive notes against a single evaluation and checked stop handling and modulation phase. Neither simulation runs the audio hardware for that length of time.

The original app comparison matched 53,865 note events across 40 scores. The processor tests measured dry and wet PCM and verified the FFT bypass against the dry reference. The original comparison covers note timing and controls, excluding sample-by-sample audio equivalence. See [native development checks](README.md#development-checks) for commands.

Run `python3 iplug/check_live.py` to repeat the checks with the local standalone.

| Example | Seconds | Node starts | Meter readings | Peak L | Peak R | Late sends |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 01  First Steps · Notes and rests | 18.00 | 32 | 361 | 0.03697 | 0.03697 | 0 |
| 02  Afterglow · Chords and holds | 10.05 | 38 | 202 | 0.06643 | 0.06643 | 0 |
| 03  Drum Duet · Playheads and ratchets | 10.04 | 34 | 202 | 0.21213 | 0.21213 | 0 |
| 04  Writing in Circles · A self-editing grid | 10.03 | 80 | 201 | 0.04675 | 0.04675 | 0 |
| 05  Acid Circuit · Accents and slides | 10.04 | 68 | 202 | 0.32169 | 0.32169 | 0 |
| Late Train · Swing · 4 bars | 8.58 | 130 | 172 | 0.29398 | 0.29398 | 0 |
| Turning Five · Pattern cycles · 4 bars | 7.77 | 53 | 156 | 0.21677 | 0.21677 | 0 |
| Loaded Dice · Probability · 4 bars | 7.62 | 45 | 153 | 0.15123 | 0.15123 | 0 |
| Side Street · Chord functions · 4 bars | 10.03 | 36 | 201 | 0.23751 | 0.23751 | 0 |
| Answer Line · Playhead responses · 4 bars | 8.17 | 55 | 164 | 0.23956 | 0.23180 | 0 |
| Copper Return · Phrase Answers | 10.04 | 46 | 202 | 0.31760 | 0.31760 | 0 |
| Switchback · Four-direction routing | 10.02 | 89 | 201 | 0.37980 | 0.37980 | 0 |
| Timed Flows · Launch and return | 10.00 | 20 | 201 | 0.03697 | 0.03697 | 0 |
| Compass Rose · Four-way flows | 10.04 | 63 | 202 | 0.57040 | 0.56612 | 0 |
| Borrowed Seconds · Variable-speed flow | 10.02 | 72 | 201 | 0.31698 | 0.31698 | 0 |
| Crossroads · Paths and branches · 4 bars | 8.32 | 45 | 167 | 0.21412 | 0.21412 | 0 |
| Three Speeds · Grid sampler | 10.04 | 17 | 202 | 0.03697 | 0.03697 | 0 |
| Loose Hinge · Decimal tape speeds | 10.04 | 49 | 202 | 0.21452 | 0.21452 | 0 |
| Splice · Slicing and reversal · 4 bars | 8.01 | 28 | 161 | 0.15440 | 0.15440 | 0 |
| Slow Glass · Filter modulation · 4 bars | 9.65 | 107 | 193 | 0.20446 | 0.20446 | 0 |
| First Reverb · Dry and wet | 10.05 | 19 | 202 | 0.19224 | 0.18731 | 0 |
| Vacancy Light · Hall comparison | 10.02 | 97 | 201 | 0.08371 | 0.06424 | 0 |
| Acid Song · Arranging sections | 10.03 | 78 | 201 | 0.35571 | 0.35571 | 0 |
| Second Story · Section development · 4 bars | 8.01 | 35 | 161 | 0.22624 | 0.22624 | 0 |
| One Bell · Reusable functions · 4 bars | 8.75 | 25 | 176 | 0.17777 | 0.17777 | 0 |
| Glass Relay · Combined techniques | 10.02 | 340 | 201 | 0.27434 | 0.21049 | 0 |
| Copper Return · Capture and variation | 10.04 | 96 | 202 | 0.40756 | 0.40756 | 0 |
| Bell Siphon | 10.02 | 94 | 201 | 0.29615 | 0.28228 | 0 |
| Black Tie Optional | 10.02 | 100 | 201 | 0.31986 | 0.31495 | 0 |
| Borrowed Light | 10.01 | 133 | 201 | 0.34764 | 0.28930 | 0 |
| Carbon Pawl | 10.02 | 108 | 201 | 0.39927 | 0.39927 | 0 |
| Cover Charge | 18.02 | 340 | 361 | 0.29923 | 0.28871 | 0 |
| False Landing | 10.00 | 151 | 201 | 0.09494 | 0.08083 | 0 |
| Rooms Left Lit | 10.01 | 91 | 201 | 0.32997 | 0.31176 | 0 |
| Shear Register | 10.03 | 128 | 202 | 0.21720 | 0.21720 | 0 |
| Slip Casting | 10.00 | 68 | 201 | 0.22041 | 0.21220 | 0 |
| Soundings Under Glass | 10.03 | 179 | 201 | 0.51552 | 0.48425 | 0 |
| The Kite String | 10.03 | 63 | 201 | 0.05759 | 0.03163 | 0 |
| The Sticking Point | 10.04 | 44 | 202 | 0.17930 | 0.09581 | 0 |
| Vacancy Light | 10.03 | 95 | 201 | 0.09561 | 0.08844 | 0 |

## Relationship checks

Run `python3 iplug/compare_relationships.py` with both apps installed in dist. Eight fixtures matched the original for 380 events in each mode, comparing playhead, onset, degree, hold and transposition. Finite evaluation and four successive eight-beat playback plans both cover a 32-beat interval. Cases include listener replacement, a listener before its donor in the file, 17-beat waits, delayed capture, pitch following, rhythm following, rests and source queries.

The rolling comparison across the catalogue matched 53,865 events across 40 scores. Songs use the arrangement timeline. Open grids use the rolling playback plans. The muted server recorded zero late sends during First Steps (18.02 s, four edits), Answer Line (8.15 s) and Copper Return (10.04 s).
