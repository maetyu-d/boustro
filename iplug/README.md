# boustro Native

[Download the native build](https://github.com/maetyu-d/boustro/releases/tag/v0.3.1). This experimental standalone has a C++17 score engine, an Objective-C++ AppKit host and iPlug2 IGraphics canvases for Grid, Arrangement, Flows and the transport. It runs the bundled scsynth for synthesis and effects. No Python or Tk runtime is needed for the native app. The original app and the earlier Metal prototype remain separate.

Use **File → Open** for JSON or a portable project folder. **Save** updates the current JSON file or open .boustro folder. In a portable project, it copies newly imported voices and effects before atomically updating project.json. Existing assets with different contents keep their filenames. **Save As** chooses a separate JSON file. Bundled examples prompt for a destination on the first save. **Save Portable Project** creates a new .boustro folder containing project.json and the compiled instruments and effects. **Move Project** moves an open, saved .boustro folder into a destination directory. Stop playback and save changes first. The destination cannot be inside the project or already contain a folder with its name. Opening custom SynthDefs asks for trust. Bundled names use the installed versions. Click a cell, type in the editor and press Command–Return to commit. Revert discards a draft. Click the canvas to return keyboard focus to it. Use 1–3 for views, Space for transport, Escape to stop, arrows to move, Shift to extend and Return to edit. Drag either sidebar divider to resize the editor or inspector. Double-click a divider to reset it. Use the wheel or pinch to zoom, right-drag to pan and Fit to reset. Follow tracks the selected playhead. Arrangement edits affect one occurrence. Use **Arrangement → Add Section** to start a timeline or insert after the selected section. Edit Section changes its scene or length. Apply Cell to Scene shares the cell with other occurrences and keeps their explicit overrides. You can also duplicate, move and remove sections or clear individual overrides.

### Playback servers

The default is a private scsynth process. To use one already running on this Mac, choose **Playback → SuperCollider Server…** and enter the UDP port. Choose the same playback block size as the server and use a 48 kHz stereo output. The server must have the necessary UGens installed. Server selection lasts for this session. **External OSC Output** separately sends musical events to another application.

Shared playback negotiates a client ID and buffer allowance before compiling the performance, loads individually named copies of the SynthDefs and creates a group for this performance. Node IDs, audio and control buses and sample buffers use the client partition. Other clients must respect the same allocation scheme. Shared pause lets the already scheduled audio finish first, up to about 400 ms. Stop releases the group and returns resources without clearing the global scheduler. As with other scsynth clients, use only trusted SynthDefs. Imported returns can use custom input and output control names. Each return maps its selected stereo input into the client's audio partition and routes to stereo output 0. Routing controls are fixed for the lifetime of that return. Client IDs above 31 or insufficient bus or sample allocation require private playback. WAV export always uses a separate offline server.

### Polytemporal grids

In Grid, select a rectangle with Shift and the arrow keys. Choose **Grid → Regions → Name Selected Region**, then **Grid → Regions → Region Tempo** and choose that name. Independent playheads can share the master clock while running at different local speeds. The cyan outline shows a clocked region. Its label shows the effective rate including subdivisions.

At 120 master BPM, leave the first region unchanged and set a second to 180 BPM. Three one-beat steps in the second take as long as two in the first. Leave Start BPM blank to track project tempo. Subdivisions multiply the local rate. For an acceleration, use 90 start BPM, 180 target BPM and 16 master beats. The ramp runs once from the beginning of the score, then holds its target. Reverse those tempos to slow down.

The region containing the starting cell of a step controls its timing through the next step, including holds and ratchets. When regions overlap, the last clocked region in project order wins. Outside clocked regions the master tempo applies. Arrangement boundaries, explicit flow spans, recording lengths, tape speed and automation remain on their existing clocks. Flow curves warp the regional step times. Use **Remove Clock** to keep the named area and restore normal timing.

The native JSON format accepts a clock object on each named region, for example `"clock": {"bpm": 90, "target": 180, "beats": 16, "subdivisions": 1}`. The original Python application does not implement these clocks.

### Performance mode

Commit any draft, then choose **Playback → Performance Mode** (Shift–Command–P). The editor and inspectors make way for the score. Use 1, 2 and 3 for Grid, Arrangement and Flows. Space plays or pauses, F freezes or resumes the transport, and Escape stops playback. New launches skip the count-in.

Choose a part and press M to mute or unmute it. In Grid, click inside its sequence to change its starting cell. These changes apply to the performance copy only. Reset restores the authored playheads. Finish a freeze before changing the playheads. Exit with Shift–Command–P or the Exit button.

For a song, choose a section and press Return, or click its column in Arrangement. From stopped, playback starts at that occurrence without a count-in. While playing, choose **Beat**, **1 bar** (default), **2 bars** or **4 bars**. The transport counts down to the first master-clock boundary beyond the scheduling lead of half a second plus processing latency. A request close to a boundary may therefore use the following one. The bar length comes from the song. Regional tempos do not shift launch boundaries.

The selected occurrence and its following sections replace the remaining live timeline. Common parts can continue across the boundary, and effects keep running. Launching changes the performance only. The original arrangement remains available for further launches. Stop to clear the live timeline. Wait for the current launch before making another selection. If compilation misses the boundary, the server graph is incompatible or the song ends too soon, the previous performance continues and the status line explains why. The section picker is inactive for a grid without a song.

The moving light follows the playhead direction. Small ticks divide the step into quarters and each part leaves a fading trace for one and a half beats. The line under the transport marks quarter-beat subdivisions. macOS Reduce Motion suppresses the additional motion effects.

### Reading the views

When stopped, Flows silently previews the first 32 beats of the authored score. It shows the first pass of each launch and separates opposing directions. A diamond marks the entry cell, arrows show direction and a circle marks the last sounding position. The preview draws up to 128 routes with 256 positions each.

![Compass Rose preview](reference/compass-preview.png)

A bright edge marks a sounding cell. The short line below the note advances through its duration. In Flows, arrowheads and fading paths indicate the direction of travel. The white ticks on a flow's launch cell record the spacing of visited cells. Arrangement uses the part colours to show current note progress and a coral line at the top of the current section to show elapsed time.

### Suspend a performance in memory

During private playback choose **Playback → Performance State → Suspend Performance in Memory** to keep the actual synthesis graph, recorded samples, envelopes, delay lines, active voices and sequencer together. The scheduler finishes the audio already sent to the server and suspends the graph at a processing block boundary. You can then work on another project. **Playback → Performance State → Resume Suspended Performance** returns to the same server and opens the suspended score as an unsaved document. Save it under a new name if you want to keep the score.

One performance can be suspended at a time. It occupies memory until resumed, discarded or the app closes. External OSC, shared servers and silent mode are excluded. This is a single-use continuation within the session. It cannot recover from quitting the app, a server crash or an audio device reset. For a portable file, use Save Evolved Snapshot.

### Restart the application while retaining DSP

Choose **Playback → Performance State → Restart App and Preserve Audio…** during private playback. Commit cell drafts and wait for edits to finish first. The scheduler pauses the graph at a block boundary. The app then replaces its running executable and passes the connected audio socket and the host lifetime pipe to the new instance. Playback resumes automatically from the suspended frame. The document reopens as an unsaved copy, so save a separate project first.

The audio process must remain alive. A normal quit, system reboot or server crash ends the graph. This command is unavailable while another performance is suspended, when rebuilding from a warm snapshot, or with external OSC, shared playback or silent mode. It pauses the sound during restart. Use a disk snapshot for recovery after a shutdown.

### Recover after losing the audio server or restarting the Mac

During private playback with external OSC disabled, boustro saves the last committed score, accepted scheduling windows, block size and playback frame to `~/Library/Application Support/boustro/Recovery/performance.json`. The first checkpoint is due shortly after playback starts. Later checkpoints replace it about every five seconds. The file stays on the Mac after the app closes and the next eligible performance replaces it. Keep separate snapshots of performances you want to retain.

If the private server exits unexpectedly while playing, boustro attempts one automatic restart from its last known frame. It waits for ten seconds of successful playback before allowing another automatic attempt. Paused playback, pending changes, drafts, shared servers and external OSC do not trigger an automatic restart. After a reboot choose **Playback → Performance State → Recover Last Performance…**, then press Play. With private playback, warm reconstruction runs muted from the beginning in real time. No audio is sent to an external OSC destination during the muted pre-roll.

The private engine also stores a random seed and versioned checkpoints for **GaldrOsc**, **GaldrSnow** and **GutterSynth**. These contain the oscillator phases, snow grains and their random generator, or the Duffing oscillator, modal histories, active oversampling filters, smoothing controls and DC blocker. During muted reconstruction each matching unit reloads its own state at the corresponding point in its lifetime. It then reports its state back for a byte comparison.

Private checkpoint types 34–49 cover BLOsc, HarmonicOsc, NeoFormant, NeoVarSawOsc, OscBank, VarShapeOsc, VosimOsc, ZOsc, AnalogBassDrum, AnalogSnareDrum, StringVoice, CrossoverDistortion, SmoothDecimator, Decimator, Disintegrator and MdaPiano. StringVoice stores both delay lines and their cursors. The piano stores sample position, stereo comb, filter and envelope state. Randomised snare, string and disintegration processing uses individual streams during private playback. SineShaper has no persistent history.

The native AnalogDegrade adapter saves its per-unit random stream, filter, noise gain, envelope detector and output smoothing in a 26-word history. The constructor primes the processor before starting the checkpoint clock.

**Tape Damage** also checkpoints **AnalogChew** and **AnalogLoss** at 48 kHz. AnalogChew saves dropout timing, smoothing, filter history and its random stream. In private playback each instance has its own random generator, so the pattern of dropouts can differ from earlier versions. AnalogLoss saves its coefficients, delay line, write position and head bump filter. **Tuned Body** saves all 24 Resonator mode histories and four parameter ramps. Use the original resolution and position when restoring.

The private server also saves 36 stock filter types, including LeakDC, LPF, HPF, RLPF, RHPF, Lag, Decay, Resonz and Ringz. These records use the node ID, filter type and unit index within the synth, so repeated filters have separate histories. Filter checkpoints begin after half a second. Shorter sounds depend on replay. See `filter_sources.py` for the complete list. The rest of the mix still relies on replay.

### Private server timing and imported DSP

At 48 kHz the private server anchors its first timed OSC bundle to an audio block. It computes later block boundaries from the total number of frames since that origin. Immediate OSC messages still run on arrival. Shared servers, export rendering and other device rates use their existing clocks. If the hardware clock drifts from system time, a long performance can drift relative to external OSC clients.

An imported **SynthDef** is a graph. The same supported units get the same checkpoint handling in imported and bundled graphs. The journal records the SHA-256 digest of each imported definition. If the set of imports or a saved digest changes, start a new performance or restore the original files. The digest identifies the compiled graph, not the code in a separately installed binary. Earlier snapshots without digests still rely on the existing trust and name checks.

A native **UGen** can opt in using `ImportedHistory.hpp`. See `examples/ImportedTank.cpp` for a stereo feedback processor. Register the module with `boustro::connectHistory()` at plug-in load, initialise a separate history clock for each instance, and call `process` before computing each audio block. Use a stable schema number from 17 through 32 and increment its version when changing the layout. Provide a fixed number of finite float values bounded by 1e9 in magnitude. Use `boustro::Scalar<T>::save` and `load` to pack uint32_t, uint64_t and finite double fields into two or four float words. Each word is an exact integer from 0 to 65535. Decode into temporaries and check parameter ranges before committing state. New checkpoints fingerprint the entire bundled extra module set. Changes require a fresh performance. Older checkpoints without module fingerprints replay external units from the start. Validate all positions and sizes before mutating the unit. Do not save pointers, paths or object layouts. A loader that returns false declines the state. Private replay needs the same plug-in build, graph, rate, control history and block size.

To package trusted additional arm64 .scx modules, set `BOUSTRO_EXTRA_SCX` to a directory containing only the desired modules when running `bash iplug/native.sh`. Use a fresh `BOUSTRO_NATIVE_BUNDLE` path. The build signs each extra module and refuses filename collisions. A project file cannot install executable code. Unknown third-party units without adapters depend on deterministic replay. External inputs, unseeded randomness and unavailable plug-ins can prevent exact reproduction.

### Comparing recovered audio

`python3 -Bu iplug/check_mix.py import fft hall diffuse echo tape modal gutter` runs muted playback with a fixed random seed and a final stereo probe. Each case has an uninterrupted reference, an abrupt exit of the dedicated child followed by automatic recovery, and a fresh app process loading the disk checkpoint. The check compares float32 bytes on both channels for 48,000 consecutive frames starting at the scheduled reveal block, including any declared FFT latency. It checks for silence, nonfinite values and late sends. There is no waveform alignment or gain adjustment. The check excludes the outage and muted warm-up, and does not establish identity over a whole performance or a physical machine reboot.

`python3 -Bu iplug/check_whole_mix.py` checks a finite echo score and the original Late Train study through the final second of scheduled decay. Set `BOUSTRO_CRASH_AT` in seconds to vary the interruption. Use finite score names as arguments for other zero-latency arrangements. The private driver publishes the completed block count. The test independently captures the stereo bus, checks the prefix against that count, verifies silent warm-up, and compares the joined performance byte for byte against an uninterrupted run. The disk test rewinds to a checkpoint saved before the server died. The audio device outage is excluded and no machine restart is performed.

Private linear playback uses the completed frame count after server loss. After a pause, handoff or seek the transport can still fall back to elapsed time. Delay, comb and allpass checkpoints include the interpolation and feedback values used to begin the next control ramp. Older buffer-only records with a different length are skipped during replay.

`bash iplug/check_imported.sh` builds an example third-party UGen in a temporary copy of the app and feeds it through the normal external SynthDef loader. The test registration lives only in that process. The installed app does not acquire the example module.


### Large audio histories

The private engine shares a 32 MiB pool with its own scsynth. Up to 128 large histories fit, each with up to 561,412 float values. The server skips a busy slot instead of waiting for the app. Once either limit is reached, additional units rely on replay. Slots remain reserved for the lifetime of the server. Each history is matched by node, unit index, processor type, block size, checkpoint number and length.

| Processing | Data restored |
| --- | --- |
| Delay, Comb and Allpass (N, L, C) | Written samples in the delay line |
| FreeVerb and FreeVerb2 | Delay lines and recursive filter histories |
| Long Hall (JPverb) | Faust recursive memories and delay arrays |
| Diffuse Hall (NHHall) | Delay and allpass lines, shelf filters, DC blocker, feedback and random modulation |
| FFT, IFFT and PV_MagFreeze | Analysis window, overlap-add samples, frozen magnitudes, DC and Nyquist bins |

Replay advances read/write cursors, controls, transform plans and timing to the checkpoint before applying each history. A change to the graph or automation can change the resulting audio. No process memory or plug-in pointers are saved. This is not a generic way to restore arbitrary imported UGens. Only use trusted snapshots and SynthDefs.

The separate small-state journal covers up to 128 unit records. The units report about twice per second, independently of the five-second disk save. This requires matching node order, sample rate, block size and input history. Changes to a score, live routing or a missing record can prevent an exact match. Fast sequencing resume and shared servers skip private state restoration. The rest of the SynthDef graph, other plug-ins, external signals and recording buffers still depend on reconstruction. Use **Save Evolved Snapshot** to retain captured samples, or **Restart App and Preserve Audio…** for a planned application restart that keeps the original DSP alive.

### Performance snapshots

**File → Save Evolved Snapshot** stores the project, playback frame, processing block size and accepted live revisions. Each in-place revision records the first score frame controlled by the new plan. A rolling grid also records the scheduling window so multiple revisions in a window can replay in order. Finite songs retain earlier cell sources, playhead settings and arrangement instructions. When a structural edit restarts grid evaluation, recovery reconstructs the revised sequencer from beat zero and changes the audible score at the original edit frame. Recovery recompiles prior versions and preserves the cues already dispatched before each boundary. If a private server exits with an unfinished draft, the editor keeps the draft while playback recovers the accepted score. Draft text is not written into the automatic recovery file. Finish pending edits before saving. During private or shared playback with sample buffers, choosing Save briefly pauses the transport to copy the allocated stereo buffers. Float32 samples are stored in network byte order as base64 in the JSON. Both rolling banks are included, so long recordings can make a large file. A session that was already paused stays paused.

Open a native snapshot and press Play. **Playback → Performance State → Rebuild Audio on Snapshot Resume** defaults on for private playback. The app runs the score from zero in real time with the output muted, then opens the output at the saved position after processing latency. A three-minute position takes three minutes to reconstruct. This lets active synths, delay lines and reverbs evolve without sending historical events to external OSC. Unseeded synthesis, external input and edits made during a performance can change the reconstructed sound. Rebuilding an open grid beyond 16 beats re-records earlier takes because its two banks are reused.

Turn that option off for fast resume. The scheduler reconstructs prior sequencing windows on a worker, skips previous note triggers and loads embedded recordings into the selected server. Choose this for the original recorded samples after many bank changes. Already sounding notes, unfinished recordings and effect tails need real-time rebuilding. Shared playback uses fast resume and uploads only into buffers allocated to the current client. Silent playback skips buffer uploads. **Restart from Beginning** clears the resume position. Standard Save As and WAV export operate on the authored score.

### Live structure

During private or shared rolling playback you can add, remove or redirect a playhead, assign a built-in instrument, edit defaults, add a built-in effect return, change sequence boundaries or resize the grid around existing content. Editable transports preload the standard SynthDefs. Heavy patches may still need a different playback block size. Structural edits are compiled against the current timeline. Compatible changes retain the graph. When the node layout changes, the scheduler can replace the graph at a single timestamp after the last dispatched frame. If effect returns are present, a change that needs a replacement graph instead requests a second server or client partition. At the handoff boustro suspends the old instrument groups and lets their existing effect returns ring until both channels stay below −100 dBFS for 60 consecutive readings at 20 Hz. The probes subtract the signal entering the group from the signal leaving it, so other clients do not keep a return alive. A frozen or self-oscillating return can keep its server alive indefinitely. Pause, Stop and the end of playback release the outgoing graphs. The outgoing graph consumes resources while it decays. Sustained instrument voices and spectral processors do not receive this return-tail treatment. For edits that cannot fit into a single bundle or require a different buffer layout, DSP latency or set of definitions, the player can prepare a replacement server or a second client partition while the first graph plays. Shared playback needs a spare client slot and the existing server block size. The app schedules the new graph at a future frame. The player tracks the last scheduled recording in each bank slot. During a handoff it matches takes by name, start frame and duration. Matching recordings move to their revised positions even when bank capacity changes. New and ambiguous slots start silent. The background transfer is a point-in-time copy and does not track further writes during the transition. The new graph recreates processor nodes and cannot inherit arbitrary UGen memory. Replacing a graph is different from suspending it. If the new graph cannot be prepared in time, the original keeps playing. Section edits also request a live update.

Original version-one snapshots offer two import choices. **Open Evolved Grid** extracts saved cell instructions and starts at beat zero. **Reconstruct Playback** schedules from the original score through its saved beat. The second choice cannot exactly restore manually changed random state, external input or edits absent from that score. Native snapshots have their own JSON format. Original snapshot files exclude sample data. Neither format serialises arbitrary internal UGen state. Opening a snapshot never sets it as the ordinary JSON save destination.

**Playback → Restart on Current Grid** materialises the cell writes, direct note edits and transpositions due by the audible beat, then returns to the start. **Restore Authored Grid** returns to the pre-restart cells. Both operations support grid undo. **Playback → Play from Selected Section** starts from its downbeat.

### Instruments and phrases

**Instruments → Browse and Audition…** opens with **Instrument phrase**, a four-beat preview at the project tempo. Stock presets include Galdr arpeggios and sustained chords, Gutter contact changes, acid slides and drum rolls. You can also choose Single note, one bar from a playhead or a captured phrase. Selecting a part in Arrangement targets that part. Otherwise the browser uses the Grid inspector. The one-bar preview uses the latest complete interval with notes when available. Otherwise it searches from the selected section or the beginning, preserving pitch and shared articulation controls.

**Instruments → Audition SynthDefs…** accepts multiple trusted compiled files. The browser lists just the opened instruments. A matching bundled definition keeps its tuned settings. Unrecognised files start with suggested pitch and gate controls. Use **Edit Mapping…** beside the search field to change the binding name, pitch control, tuning, lifetime, release gate and control aliases before listening. If the name is already taken, the editor suggests a new one. Applying changes updates the temporary browser entry and clears the custom pitch so you can hear its new example phrase. Closing the browser discards temporary changes. **Add to Project** keeps the revised binding. **Edit Imported Instrument…** can refine an installed external voice later. A changed external file must be opened again.

Filter the browser by bank, instrument name or SynthDef. Select **Audition all matching voices** and press **Audition** to hear each matching example at the project tempo. **Next** skips ahead and **Stop** returns to the browser with the current instrument selected. The queue always uses each instrument’s example phrase.

Leave the pitch field blank to hear the example. In Instrument phrase mode, enter a value in the instrument’s pitch units (for example MIDI `60`, frequency `220` or ratio `3/2`) for a two-beat hold in a four-beat preview. **Use Note…** offers the distinct instructions from that phrase or the custom note. Choose **Draft** to open the instruction in the Grid editor. **Add and Draft** also installs a missing binding. The draft names the instrument explicitly and leaves the playhead assignment unchanged. Commit to apply the cell or revert to discard the draft.

Run `python3 -Bu iplug/compare_auditions.py` to render all 42 stock phrases and compare their onsets, degrees, frequencies, holds and controls with the original browser.

**Add to Project** installs the binding without changing any playhead. **Assign** checks a separate copy of the arrangement or the first 64 beats of a free-running grid. If evaluation fails, the browser reports the error and leaves the score unchanged. A successful check covers the path evaluated. Later branches and future live edits may use other controls.

**Save Selected Instrument to Library** keeps an instrument and its defaults in the local native preferences. Imports also appear under Library in Browse and Audition. Rename or remove an entry through **Manage Instrument Library**. The project and its files are independent of the library entry. Imported voices reference the original compiled file. For a portable copy save a .boustro project. **Edit Imported Instrument** can locate a missing definition, change node lifetime and gate, or assign controls such as `tone=cutoff, amp`. Removing a mapping can invalidate cell code that still uses it.

Capture specific lanes with `a=capture(lead,start:0,end:4,lanes:[0],column:1)`. Use `b=a.sliceX(width:3)`, then `play(b[1])` or `c=b.interleaveX(strip:1)`. The last partition can be shorter. Use `a.repeat(y:2).mirror(axis:\y)` for layered rows. Replacement pools may contain compatible named strips or one-slot bundles. Instrument replacement validates every candidate against event controls and tuning, including at zero amount.

Use **File → New Score** to start a 16 × 8 grid and **Grid → Tempo** to set its speed. With the grid focused, drag or Shift-click to select a rectangle. Command-C, X and V copy, cut and paste cells. Command-Z and Shift-Command-Z undo and redo grid changes. The Edit menu also flips a selection horizontally or vertically. The text editor has its own undo history.

**Grid → Resize Grid** changes the number of columns and rows, including during private or shared grid playback. A sequence covering the entire grid follows the new size. Smaller regions keep their coordinates. The editor refuses to crop cells, regions or playheads. Select a cell and use **Edit → Move Playhead to Cell** to set the selected playhead’s start and direction. On grids without an arrangement, **Add Playhead at Cell** creates a new part using the selected instrument. Grid undo and redo include these edits and instrument assignments.

**Instruments** groups 42 presets into Acid, GutterSynth and Galdr. Choose a preset to audition a single note, the selected playhead’s first sounding bar, or the current captured phrase before assigning it. Compatible controls carry across within the new instrument’s bounds. **Effects** adds named returns, including repeated instances of the same processor. To import a compiled effect, choose its stereo input and output bus controls. Only use trusted SynthDefs.

For a delay, add the return named `dub`, then put `send(\dub, 0.3)` before the notes in the part. Use `fx(\dub, time: 3/4)` to set a three-quarter-beat delay. At 90 BPM this gives a half-second echo. **Insert Send in Cell Editor** and **Insert Effect Change** draft these commands for editing. Commit to apply. Control names and beat units come from the project binding.

## Authoring tools

**Edit → Insert Cell Template** drafts instructions in eight groups. Commit to apply them. **Transform Selection** accepts chained transformations, for example `mirror(axis:\x).repeat(x:2)`. The result starts at the top left, can overwrite cells beside the selection and supports grid undo. Use **Score** to name, select and redefine sequences and regions, copy a sequence to the active cell, assign a playhead, or duplicate, mute and remove playheads. Adding and removing playheads is available on open grids. **Grid → Edit Selected Playhead** changes the starting grid position, direction, sequence, instrument and audible state together. Undo restores all six fields.

Slice a named region into strips with `parts=riff.sliceX(width:3)`. Use `parts[0]` for the first strip or `parts.interleaveX(strip:1)` to weave the strips together. A shorter last strip is retained. For a partial shuffle try `riff.randomise(target:\columns,strip:2,amount:75,seed:17)`. To change numeric literals use `riff.randomise(target:\numeric,method:\replace,min:1,max:7,step:2,seed:18)`. Numeric changes include duration and control values. Use an explicit seed for a repeatable result independent of the playhead random stream.

**Instruments → Duplicate and Assign Instrument** creates an independent binding with its own defaults. Choose a control in the inspector, then use **Edit Selected Control Default**. Fractions are allowed. Clear the field to remove an override. The change applies to all parts using that binding.

**Phrase → Capture Phrase** takes notes from completed beats of the selected playhead in the most recent playback. The editor retains up to 32,768 note events and starts a new history on Play from stopped. Select an exclusive end beat and a column span dividing the range exactly. Inspect notes, edit the column range, reverse column order, repeat, undo or restore the original. Auditions and stereo WAV exports use the captured note events and their instruments, without the full mix, send effects or audio buffers. A portable phrase project writes a single row of timed instructions with up to 4096 cells.

## Playing and editing

**Playback → Playback Block Size → Automatic (by project)** selects 64 samples for Galdr, Gutter body or synth, long or diffuse hall, vocoder and spectral projects. Other projects start at one sample. Manual playback and WAV block choices are saved independently. The live block size stays fixed during a run.

Play starts a private scsynth over loopback. A worker sends timestamped bundles with a 400 ms lead for blocks of 64 samples or larger and 100 ms for smaller blocks. Turn off **Playback → One-Bar Count-In** for a direct start. Pause clears queued bundles and suspends the server graph. Stop retires the private server. Export runs separately in non-real time.

Open grids continue until Stop or until every active playhead stops. **Playback → Grid Export Length** selects a finite export. The next eight beats are prepared on a worker with the current positions, control curves, variables and random state. Songs run through the arranged timeline.

Use `resetCounter(\beat, every:4, chance:1/2)` for probabilistic local resets and `cancelReset(\beat)` to remove the rule. After initialising `n`, try `rampCounter(\n, to:rand(7), beats:3/2, stepped:true)`. These operations leave the transport clock running.

Use `spectral(\memory, source:1, decay:4)` to borrow a second playhead's spectrum. Other modes include `\envelope`, `\morph` and `\freeze`. Try `vocode(\classic, source:1, alternate:2, bands:32)` or `vocode(\fft, source:1, size:1024)`. Use `spectral(\off)` or `vocode(\off)` for bypass. Processor changes can be programmed in grid cells or arrangement entries. FFT processing reserves a fixed delay for the pass. Offline exports remove the leading delay.

Commit a Grid cell or an Arrangement occurrence while playing to prepare a revised score. A compatible revision takes over after the send horizon. The editor keeps playing the last valid plan if compilation fails. Changes to existing node structure, compiled voices or recording allocations can require a restart. Reordering sections submits an updated arrangement for live scheduling. Set and Ramp in the inspector insert editable instructions using the selected instrument’s controls.

**Playback → External OSC Output** provides a UDP destination, eight editable routes and silent mode. The destination and templates persist. Sending starts disabled each launch. With Silent playback enabled, notes can drive another application without running the local synth server. Applying a new configuration stops playback.

**Instruments → Import SynthDefs** reads a single version 2 definition per file. Import the same file again with a different binding name to give each instrument its own pitch settings, release policy and control aliases. Portable projects store one copy of the shared definition. Different imported instrument revisions can share an internal SynthDef name. Give each a distinct binding name. The app uses private copies during playback and export, and keeps each revision in portable projects. Effects still need distinct internal names. Select the primary control and pitch mode, then a gate or one-shot behaviour. Browse and Audition offers a one-note preview and assignment to the selected playhead. Saved JSON references the original file. Keep it in place and use only trusted voices.

## Development checks

Start with the iPlug2 sources fetched and the Metal helper bundle built as described below. From the repository root, run the following on Apple silicon.

```sh
clang++ -std=c++17 iplug/ratchet_tests.cpp -o build/ratchet-tests && build/ratchet-tests
clang++ -std=c++17 iplug/counter_tests.cpp -o build/counter-tests && build/counter-tests
clang++ -std=c++17 iplug/relationship_tests.cpp -o build/relationship-tests && build/relationship-tests
clang++ -std=c++17 iplug/stream_tests.cpp -o build/stream-tests && build/stream-tests
clang++ -std=c++17 iplug/processor_tests.cpp -o build/processor-tests && build/processor-tests
clang++ -std=c++17 -O2 iplug/score_tests.cpp -o build/score-tests && build/score-tests
clang++ -std=c++17 iplug/timeline_tests.cpp -o build/timeline-tests && build/timeline-tests
clang++ -std=c++17 iplug/synthdef_tests.cpp -o build/synthdef-tests && build/synthdef-tests examples/synthdefs/{acid,effects,collections/galdr,collections/gutter}/*.scsyndef
bash iplug/native.sh
clang++ -std=c++17 iplug/shared_tests.cpp -o build/shared-tests && build/shared-tests
mkdir -p build/automation-tests/ar build/automation-tests/kr
/Applications/SuperCollider.app/Contents/MacOS/sclang -D "$PWD/iplug/automation_tests.scd"
for rate in ar kr; do
  "dist/boustro Native.app/Contents/MacOS/boustro" --check --finite-bank --test-import "$PWD/build/automation-tests/$rate/boustroTone.scsyndef" || exit 1
done
clang++ -std=c++17 iplug/advanced_tests.cpp -o build/advanced-tests && build/advanced-tests
for test in snapshot library instrument-form stream processors package panes sections stock phrase flow-preview; do
  "dist/boustro Native.app/Contents/MacOS/boustro" --check --test-"$test" || exit 1
done
python3 iplug/compare_native.py --rolling
python3 iplug/compare_relationships.py
python3 iplug/compare_advanced.py
python3 -B iplug/compare_snapshots.py
python3 -B iplug/check_shared.py first-steps bell-siphon
bash iplug/check_plugin_state.sh
python3 -B iplug/check_recovery.py
python3 -B iplug/check_restoration.py
python3 -B iplug/check_restart.py
python3 -B iplug/check_shared.py --structural-test --switch-test --archive-test --tail-test --long-tail
bash iplug/native.sh --test-sections
"dist/boustro Native.app/Contents/MacOS/boustro" --check --test-live --test-silent
python3 iplug/check_host.py
python3 iplug/check_live.py
```

The app builds its standalone server from SuperCollider 3.14.1 source. Use a full checkout at `build/sc314-headers`, including the pinned `external_libraries/nova-tt` submodule, or point `SC_INCLUDE` at that checkout’s `include` directory. The server build requires CMake, Ninja, the macOS command-line tools and the Metal app’s bundled libsndfile. The driver and shutdown patches in `frame_server.py` are generated in the build directory without editing upstream files. The filter adapter requires the original SuperCollider 3.14.1 `server/plugins/FilterUGens.cpp`. Set `SC_FILTERS` to the file or use the matching Git checkout above. The build checks the source digest before generating the private module.

For the delay, reverb and FFT adapters use the SuperCollider 3.14.1 checkout (commit `426edf6d8742e1cc3bd85b51ca0c4e595d37a903`) or set `SC_PLUGINS` to its `server/plugins` directory. The generator verifies the source digests. Julian Parker’s JPverb with Till Bovermann’s fixes and Nathan Ho’s NHHall are built from the source archives in `examples/synthdefs/effects`.

The standalone build also needs sc3-plugins revision `800db95593579590f6121446b2221ef55a14173c` in `build/sc3-upstream` or `SC3_SRC`. The two source generators stage their work in `build/daisy-state` and `build/sc3-state`. Run `bash iplug/check_daisy.sh` then `bash iplug/check_sc3.sh` to compare restored voices after different input histories at seven block sizes.

The tape, oscillator, drum, physical modelling and resonator wrappers use Mads Kjeldgaard’s [portedplugins](https://github.com/madskjeldgaard/portedplugins) at revision `a150a6340949f884739f18db8d4cd61158ee8d12`. Initialise its DaisySP submodule at revision `6ad2e5928b1b0af924ae7e6cd23d08967acb8864`. Place this checkout in `build/ported-upstream` or set `PORTED_SRC` to its root. The build generates adapted sources in `build/tape-state` without editing the checkout.

The tests compare individual restored units with continuously running units sample by sample under identical inputs. Use the separate stereo comparison above for mixed output. The recovery test uses a dedicated server and a separate temporary checkpoint directory.

The build command ad-hoc signs the standalone, verifies the signature and runs native graphics, editing, timing and offline render tests. For a shorter run use `bash iplug/native.sh --only three-speeds first-reverb study-06-answer-line`. The comparator needs the original standalone at `dist/boustro.app`. It compares full timelines and 32 beats of open grids, checking lane, beat, degree, hold, transposition and note controls with absolute tolerance 1e-7. It also checks OSC clock calculations at seven block sizes. It does not compare every non-note event or prove identical audio.

The 33 muted cases in `check_restoration.py` exercise both recorded-buffer restore modes, two warm rebuilds, six structural edits in one run, a suspended reverb tail, an executable restart, short and long outgoing returns, pausing an outgoing return, losing the active server while a hall is ringing and live server replacements with both fixed and expanded recording banks, and fresh-process readback of each bank. The chain tests check two overlapping hall returns after a playhead edit, live and after a cold restart. The continuous recording tests compare a take spanning a bank resize across two processes. The restart test requires one server startup, stereo energy after resuming and no new synth nodes. The swap test meters the outgoing graph independently after the cut. The replacement test adds a recording buffer and then an FFT processor, and checks the editor revision, playback block size and late sends. These checks do not establish sample-identical output across audio device restarts or uninterrupted output at a server switch.

## Native language coverage

Fifteen comparison fixtures check structural edits, seeded pattern cycles, smooth random wave values, pitch attraction, addressed edits and fractional transposition. Captured phrases support seeded pitch, hold and control shuffles or replacements. For example, `play(a.randomise(target:\hold,method:\replace,values:[1/4,1/2,1],seed:4))` keeps the onsets while varying gate lengths. Use `target:\parameter,param:\amp` for amplitude or shuffle whole columns with `play(a.randomise(target:\columns,seed:3))`. The 24 relationship fixtures compare note timing, pitch, hold, transposition and amp in both finite and rolling modes. They include a phrase that is sliced, mirrored, reharmonised and repeated. The separate advanced C++ suite checks actual frequency calculations for all eight pitch mappings, invalid placement rollback and modulation cancellation.

## Variable recording length

Put these five cells in a looping row. Each pass lasts eight beats. The first pass records one beat and the next records two. Replay takes half as long as the capture.

    n=1+((beat/8)%2)
    recordAudio(\swell,beats:n)
    note(0,step:3)
    replayAudio(\swell,speed:2)
    note(4,step:5-n/2)

The playhead evaluates the duration at the recording cell. A later replay uses the recorded length even if the variable has changed. A replay playhead can appear before its recorder in the project. The compiler checks the take available at the replay beat and recalculates timing from the same starting state if another playhead changes the duration. Circular timing dependencies that cannot be resolved produce an error. Wait for the recording to finish before reading it.

## Re-recording during a chop

A chop or repeated replay keeps the take it started with for all its fragments. If another playhead records under the same name, a new replay can use the replacement once it finishes recording.

Put the order and the chop in successive cells after recording and waiting for the take.

    pieces=[2,0,3,1]
    chop(\swell,4,pieces,1/4,true)

This plays four reversed slices in the specified order, each lasting a quarter beat. For replayAudio, choose one timing argument from speed, duration, step and beats. Use slice with slices, or select a range with from and to.

## Arrangement flows

An arrangement entry can send a playhead through another part of the grid for a fixed number of beats. This example starts at the second row of the playhead’s sequence and speeds up halfway through the four beats.

    flow(cell(0,1),\right,4,curve:[3,1])

Four one-beat notes start at offsets 0, 1.5, 3 and 3.5 beats. Their holds and ratchet strokes follow the curve. Recorded audio keeps its requested playback speed and slice spacing while the curve sets the next cell’s start time.

Use world coordinates to reach outside the sequence. The following route visits three cells, alternating directions and transposing pitched notes up five semitones.

    flow(from:world.cell(0,1),direction:\right,beats:4,path:[\right,\left],cells:3,transpose:5)

Reaching the cell limit or a stop inside the route leaves the remaining time free. The playhead resumes at its saved grid position on beat four, measured from the start of the route. A new arrangement flow can replace the running route and keeps the same return point.

## Nested flows

A playhead can enter up to 32 nested flows. When it returns, it keeps the instrument, step, hold, control defaults and local values set inside the flow. Split branches get separate copies of these values. The optimized score test checks the nesting boundary on a 512 KiB worker stack.

### Counters inside a flow

A named counter such as `n` continues its ramp when the playhead enters or leaves a flow. A reset rule set on the parent also runs inside the flow. Cancelling that rule inside an ordinary flow keeps it cancelled on return.

Each nested flow has its own step and progress readings. The parent’s step ramp continues in elapsed time while a child is running. A mask uses the ramped step value. For example, these four consecutive cells in a three-beat flow play all three notes because the mask reads steps 0, 2 and 4.

    rampCounter(\flowStep,to:6,beats:3)
    mask([1,0],{note(1,step:1)})
    mask([1,0],{note(2,step:1)})
    mask([1,0],{note(3,step:1)})

### Imported instrument controls

Use **Instruments → Edit Imported Instrument** to change pitch port, pitch mode, voice policy, release control or parameter aliases. Keep one mapping per line or separate aliases with commas. The list scrolls and supports undo. Keeping the same mode preserves the current tuning. Choosing a new pitch or release port removes it from the ordinary control list when you leave the mapping text unchanged. If you edit the text yourself, each port must have a single role.

Import keeps creation-only controls such as i_decay. A port called hold is exposed as sc_hold so the note duration command remains available. A binding name beginning with a digit gains a voice_ prefix. Check the mapping before using aliases in a score. Saving the revised instrument to the library under a new name leaves the earlier preset intact.

### Imported instrument automation

For a gated or persistent instrument, boustro checks the compiled SynthDef for built-in ramp controls. When those controls are absent, it uses an audio bus for AudioControl inputs and a control bus for ordinary control inputs. The rate follows the SynthDef port even when the score uses an alias. A released note retains the value at release while later sweeps affect the remaining voices.

### Automation inside a flow

Ordinary flows share the playhead’s instrument automation. The curve determines when a cell runs. A ramp’s duration is measured in elapsed beats and can extend beyond the flow.

For example, put the following command in the first cell and a note in the next cell.

    flow(world.cell(0,1),\right,2,curve:[3,1])

Put these commands in consecutive cells on the second row.

    wait(1)
    ramp(\amp,from:0.1,to:0.7,beats:3/2)
    note(2,step:1,hits:2)

The wait lasts 1.5 elapsed beats. The two strokes arrive at beats 1.5 and 1.75 with amplitudes 0.1 and 0.2. The next note on the original row starts at beat 2 with amplitude 0.3. The ramp finishes at beat 3.

## Flow collisions

Try `splitFlow([right,left],beats:2,cells:2,collision:\merge)` in the first cell of a four-cell row with one-beat notes in the remaining cells. Both neighbours sound immediately. The branches meet on the middle note one beat later and play it once.

The default `\pass` keeps both voices. `\swap` rotates directions and `\locals` rotates local bindings in branch order. Meetings use incoming coordinates at equal due times, before the next cell runs. A shared starting cell alone does not count as a meeting. Splits run on the main playhead with up to eight directions.

## Limits

The live checker uses a zero-volume edit test and a stereo meter that replaces output with silence. It tests up to ten seconds per example, with 18-second windows for First Steps and Cover Charge. It does not establish full-length real-time performance. Use `python3 iplug/check_live.py first-steps cover-charge` for a shorter run.

Rolling playback reserves recording buffers at startup and adds more during playback when a later window needs them. The host must confirm the new buffers before their first scheduling deadline. The native engine uses floating-point beat arithmetic. Region transformations cover rectangular slices, repeat, mirror, interleaving and whole-row, column or cell shuffles. Grid partitions, partial shuffles and replacement pools are supported. Arbitrary nesting and validation of generated instructions need wider coverage. Native snapshots use replay rather than the original engine’s serialised objects. Exact cross-engine continuation, replay across replacement audio graphs and live changes to server configuration remain incomplete. Private playhead and layout edits retain earlier revisions when the server accepts the edit in place or rebuilds its groups in one bundle. Private replacements use serverStart to mark the exact start of the new DSP graph. When the server inherits recording banks, handoffPCM stores the verified initial buffers separately from later recordings. The prior wet graph continues to decay on its own server and follows pause and resume. A surviving wet server can transfer to the recovered transport. On a cold start, wetHistory can rebuild several overlapping returns. Each entry retains its score, revisions, seed, playback block size, initial bank and start and cut frames. Recovery runs each earlier graph muted on its own private server, stops dry inputs at its cut and reveals the returns on processing block boundaries. Older single-graph snapshots remain readable. Replay takes real time and cold recovery validates the full timeline before allocation. Each restored graph needs a private server, so available resources limit concurrency.

During a continuous take, both private and shared servers can switch banks without stopping the transport. Stable recordings move before the cut. For takes still being written, the new writer starts at the cut while a worker copies the earlier frames. A shared server copies directly between its two client partitions. Stable copies share an OSC bundle and a matching completion acknowledgement for up to 16 slots or 131,072 stereo frames. A larger single copy travels alone. In-flight prefixes keep their individual deadlines. The scheduler accounts for the old and new processing latency when choosing the cut. It orders delayed copies by deadline. When the current window ends too soon to prove a copy is safe, the preparation worker checks subsequent windows for reads and slot reuse. A known deadline that cannot be met rules out the cut immediately. There is no fixed four-take or ten-second transfer limit.

If the transfer cannot fit before the next read, the scheduler can retry. Private and shared transfers keep the outgoing graph running throughout preparation. The boundary search can continue while playback advances, even beyond 30 seconds. A newer edit supersedes a pending replacement. The search stops if playback stalls for 30 seconds. A score with no safe boundary may keep an edit pending indefinitely. Server I/O and checkpoint operations have separate timeouts. Explicit pause and session parking still suspend playback. An I/O failure after a committed cut can interrupt playback. Rolling grids reserve space using observed recording periods and authored names, within the server memory and partition sizes. If two banks would exceed the slot allowance, slots are allocated on first write. If uniform reservations would exceed the frame budget, the allocator starts with a minimal pair and sizes additional slots to actual recordings. It prefers the smallest available fit and can reuse an idle opposite-bank slot at the memory limit. Replays of earlier takes retain their slots through the last read, even when the same name is recorded again in that window. When a later window needs additional capacity, new physical slots are appended without renumbering existing takes. Finite arrangements and rolling grids use the negotiated shared buffer allowance. If a normal layout would exceed that allowance, they reuse idle buffers after their last scheduled read and write. Simultaneous live takes must still fit within the partition. Private playback supports up to 65,536 slot IDs. Shared playback uses the server’s negotiated buffer partition. Each graph has a budget of 32 million reserved stereo frames, subject to available memory. Recorders release their start-signal buses for reuse after the take, processing latency and four blocks of guard time. Retaining a completed take for later replay costs buffer space but no dedicated clock bus. Takes starting on the same sample share a single pulse. Its bus remains reserved until the longest take in the group finishes and the guard interval expires. On a transfer, only writers still active at the cut participate in recreating that pulse. Overlapping groups with different start samples need distinct buses.

A shared clock correction changes both how much audio needs copying and the time left before the next read. The scheduler rechecks the cumulative copy budget before accepting the adjusted cut. A rejected adjustment leaves the staged cut and prefix sizes unchanged.

Run `python3 -Bu iplug/check_shared.py --dynamic-bank --reader-first --grow-bank --short-bank --window-bank --continuous-bank --wet-bank --latency-bank --falling-bank` to exercise shared recording handoffs using an isolated local server and a second OSC client. The harness checks the other client's group and buffer contents and reports errors from the server process.

When an audio graph is replaced during sample playback, the successor resumes the active slice at its elapsed output frame. It retains the original slice boundaries, playback duration and direction across scheduling windows. A buffer in active playback must be ready at the cut.

For a private recording handoff, the staging worker creates temporary destinations and the scheduler timestamps a stereo float WAV write at the outgoing stop boundary for each pending prefix. The worker validates each file and can read the stopped source directly if the write is incomplete. If both servers exit after the writes complete, recovery can still seal the edited bank using those files while the app is running. The full set of prefixes and the replacement server's rendered frame are required. There can be an audible interruption during reconstruction. Losing both processes before the files are complete can still lose unsaved audio.

Run `python3 -Bu iplug/check_bank_offline.py` for deterministic recording and overlapping-return comparisons. Run `python3 -Bu iplug/check_overlap.py` for private-server restart comparisons on an awake Mac at 48 kHz. The live test compares a fixed second of both stereo streams individually and summed. Set `BOUSTRO_METER_DEVICE` to select an audio device for muted checks only.

Restart on Current Grid handles note and emit fields within mask, transpose and playWhenSilent wrappers. Arbitrary generated cell programs still need coverage. Structural edits between playheads and changes in recording layout need more coverage. Keep the original available for production use. See [the reference inventory](REFERENCE.md).

---

# boustro Metal

The local standalone app lives in [dist/boustro Metal.app](<../dist/boustro Metal.app>). Its bundle ID is `music.boustro.metal`. Open it alongside the original for comparison. Both editions read the same project formats and user settings. Save a copy before editing the same piece in both windows.

## What has moved

[Studio.mm](Studio.mm) implements the transport, Grid, Arrangement and Flows as new iPlug2 IGraphics controls in C++ and Objective-C++. Each surface owns an IGEditorDelegate and IGraphicsMac context using NanoVG on Metal. One canvas serves all three tabs. The transport has a separate delegate and stays available when the current view changes. No Qt, PySide or QML is packaged in this edition.

[bridge.py](bridge.py) converts the editor state to immutable drawing data. A document carries the tile descriptions or song sections. A separate frame carries the current geometry, playheads, selection, routes and clock. Cocoa queues input for the editor tick. Drawing never calls the language interpreter or sends audio messages. The score's transport worker retains ownership of scheduled audio.

This is a partial migration. The Tk window, menus, split panes, inspectors, text editor and dialogs still run in the bundled Python runtime. The interpreter, save/load, editing operations, scheduling, OSC, export and SuperCollider audio are shared with the original. This build uses the iPlug2 graphics framework in the standalone editor. It has no AU or VST entry point.

## Build and test on Apple Silicon

Use the same CPython 3.12, Tcl/Tk 9, command line tools and SuperCollider installation as the current macOS build. Run from the repository root. The first command fetches the pinned framework into the ignored build directory. The normal build without `--metal` still produces the Qt edition.

```sh
bash iplug/fetch.sh
python3 scripts/build_macos.py --metal
"dist/boustro Metal.app/Contents/MacOS/boustro" --iplug-check
python3 iplug/compare.py
python3 -m unittest -q
```

Run the UI check in a logged-in desktop session. It uses silent transport, native window input and a temporary offline stereo render. Set `BOUSTRO_CAPTURE` to an existing folder to write test frames from the app’s own Metal layers. The trace comparison requires the original v0.1.7 app in dist. It compares arrangement traces through the end and unarranged grids for 32 beats. It includes control changes. Identical event traces do not imply identical samples from stochastic SynthDefs.

## References

The [design and behaviour record](REFERENCE.md) and [inventory](reference/contract.json) describe the baseline. The source of truth for existing behaviour is Git commit `18b47f866b4409b32c35e510d41b4ea1370bc75c` (v0.1.7). Run `python3 iplug/baseline.py` only when intentionally regenerating the reference from that original bundle. It uses a disposable copy.

The pinned [iPlug2 revision](https://github.com/iPlug2/iPlug2/tree/55a2d53b5dcccbafa6ec93f3ddf6e5f8a38c65b8) and NanoVG, MetalNanoVG and NanoSVG notices ship in Contents/Resources/Notices. Keep the original and Metal bundle identifiers distinct.

## Local validation

The initial Metal build passed 219 shared regression tests. Native window tests covered cell selection, editing, resizing, transport, selecting arrangement and flow cells, live routes and a short non-silent stereo WAV. All 40 examples loaded in each of the three views. The [trace comparison](reference/events.txt) matched 106,484 events across the catalogue. Each row records the project, event count, SHA-256 of the normalized original event stream and equality with the new stream. The relocated app opened through Launch Services and its muted helper started and released eight observed synths.

The tests do not cover every dialog, physical trackpad gestures, every external OSC configuration or continuous audio playback of every piece. A complete native rewrite would also have to replace the shared Tk surface, language and scheduler while preserving this contract.

### Whole-song editing

In Arrangement, choose **Edit Song…** to change the meter, scene membership and playback order together. Enter one scene per line such as `Verse = 0 2 3`. Each timeline line gives a scene and a duration in bars, for example `Verse = 3/2`. A vertical bar separates optional occurrence overrides in JSON. Existing entry cells follow retained scene names. Applying submits the updated song. Clearing both lists removes the arrangement and stops playback. Individual section dialogs use beats and accept fractions too.

### Private device alignment

During private playback the audio host publishes its first timed Core Audio sample frame. A replacement on the same device uses that frame and the difference in processing latencies to choose its first callback. A fixed stereo delay carries the residual samples between processing blocks. This leaves the synthesizers and sample recorders on the original score timeline. When the root graph pauses, the driver records the first suspended block. Resume establishes a new device origin at that score frame. An app relaunch can retain the same server and clock mapping through an inherited descriptor and session token. See the private replay test in `reference/whole-mix.md` for the measured scope.
