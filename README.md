# boustro

boustro plays a grid of instructions. Arrows route playheads, notes and waits advance their individual clocks, and instructions can rewrite other cells as the piece runs. The desktop editor and command-line player share the same interpreter. SuperCollider’s scsynth supplies the sound.

[Download original boustro v0.1.20](https://github.com/maetyu-d/boustro/releases/tag/v0.1.20) · [Native iPlug2 edition and releases](https://github.com/maetyu-d/boustro_native)

**New to boustro?** [Learn the language from the ground up](GUIDE.md). The guide starts with one note, ends with a whole song and assumes no programming or music theory.

## Standalone macOS app

Double-click **dist/boustro.app** in Finder. You can also drag it to Applications. Press **Play** to hear a one-bar count-in before the score begins. The first click is accented. Songs use their beats per bar and patterns count four beats. All three views show the count, including during silent playback. Toggle **Playback → One-bar count-in** to start immediately. Resuming mid-score skips the count-in. The app includes Python, Tcl/Tk, Qt Quick with the Metal renderer, the sound server, its standard plug-ins and the example scores. boustro opens on **First Steps**, the first of five introductory loops. Pause and resume reuse the same server. Quitting boustro closes it. **All Sound Off** (Escape in the editor) cuts playback and auditions, clears queued notes and stops the playheads. **Play** starts the authored score again after Stop, All Sound Off, or the end of a song. A private sound server also exits if its editor is force-quit. External servers keep running. For silent editing, select **Playback → Silent playback** before pressing Play.

The meter beside **All Sound Off** shows how much of the available time the sound server is using, at its busiest in the last second. It turns amber from 70% and red with **Overload** at 100%, where the sound can break up. The status line then names the heaviest instrument and how many of its voices are sounding. Shorter holds, shorter releases or smaller chords for that instrument reduce the load. The meter shows a dash when nothing is playing.

This local build targets Apple Silicon and uses an ad-hoc signature. Public Developer ID signing and notarization require separate release credentials.

### Rebuild the app

On an Apple Silicon Mac with Xcode Command Line Tools and SuperCollider 3.14.1 in Applications, run the following from this directory.

```sh
python3 scripts/build_macos.py
python3 -m tests.smoke_macos
```

The standalone app requires an Apple Silicon Mac running macOS 12 or later. In Grid, scroll to move around, and pinch or Command-scroll to zoom under the pointer. Shift-click or drag to select a rectangle. In Arrangement, section widths follow their lengths, row badges use the Grid playhead colours, amber corners mark occurrence overrides, and the peach line shows playback. Pinch or Command-scroll to zoom around a beat. Double-click a part cell to edit its program or shift-click to toggle it.

The first build downloads about 160 MB into `build/`: a relocatable CPython 3.12 with Tcl/Tk 9.0 and the Qt 6.8.3 wheels. Versions and SHA-256 checksums are pinned in `scripts/dependencies.py`, and later builds reuse the files. Supply `--python-prefix /path/to/prefix` to use another arm64 install-only CPython 3.12, or `--supercollider /path/to/SuperCollider.app` if SuperCollider is elsewhere. These are build-time inputs. The app version is set in `boustro/__init__.py`. The smoke test opens a relocated copy through Launch Services, checks the example trace, and observes actual synth creation and release on the private bundled server.

## Explore the examples

Open **File → Examples → Start here** and work down the five numbered loops in Grid. Then choose a topic or browse **Full pieces** by title. The ten short studies carry a **4 bars** label. Each score opens in the view most useful for following it.

| Demo | Listen for | Try one edit |
|---|---|---|
| 01 [First Steps](examples/first-steps.json) | One playhead climbs three notes, leaves a beat of silence, then comes home. | Change the rest in the fourth cell to `note(7)`. |
| 02 [Afterglow](examples/overlap.json) | The high note enters while the chord underneath is still ringing. | Shorten the first chord’s hold from 3/2 to 1/2 and listen for the gap. |
| 03 [Drum Duet](examples/drum-duet.json) | A kick on beats one and three leaves room for a snare reply. Three fading snare strokes fit inside the first sixteenth of beat four. | Replace the roll with `note(49, step:1/4, hits:5, amp:0.09)`. The kick keeps time. |
| 04 [Writing in Circles](examples/melody.json) | Follow the arrows around six cells. The lower row changes the upper note’s pitch every lap. | Change `t % 8` to `t % 5`. The pitch cycle now drifts against the four accents. |
| 05 [Acid Circuit](examples/acid-techno.json) | The 303 repeats a low C, slides up to G under an accent, then glides back down. Three drum rows mark the pulse. | Change `hit:0` to `hit:1` on the G to hear a fresh filter attack. |
| Arrangement and composition → [Acid Song](examples/acid-song.json) | The same bass row slows down in Break and brightens when the kick returns in Drop. | Edit the bass entry cell in Break to change its default step. |
| Harmony and interaction → [Copper Return · Phrase Answers](examples/copper-return-phrase-answers.json) | Across eight bars, a snare roll gets two answers: one held G, then a melody that borrows every stroke’s timing and strength. | Raise the amplitude of one snare stroke and hear the corresponding note in Afterimage. |
| Routing and flows → [Switchback](examples/switchback.json) | Independent routes run in four directions. A branch sends the bass through a short or a long reply. | Enable Follow for playhead 0 and change the branch at (4, 2). |
| Arrangement and composition → [Copper Return](examples/copper-return.json) | The bass rewrites itself and the answer mirrors a captured melody. Two Pressure sections open the filter at different speeds. | Start each Pressure from its header and listen for the octave slide and returning lead note. |
| Full pieces → [Shear Register](examples/shear-register.json) | Eleven playheads change phase across nineteen sections. The dry snare divides its pickup into two strokes in Backlash and three in Ratchet. | Change `teeth` in the Ratchet entry for playhead 10. The hand-pitched pawl triplet keeps its contour. |

## The Sticking Point

Open **File → Examples → Full pieces → The Sticking Point** for a 96-bar piece at 108 BPM. GutterSynth carries the first half alone. At 1:47 a half-time 309 kick and offbeat hats enter in **Back pressure**. The returning **Catch** adds a 309 snare and shifts the kick to every beat. The drums drop out for **Runout**. A low bowed tone opens under a four-note call, D–A–E♭–D. A blunt heel stroke marks four beats while a higher pawl clicks every five eighths. At 1:11 the low tone and heel disappear. At 2:40 six GutterSynth parts and the drum trio meet in **Breakaway**. Four exposed notes close the piece. [Editable score](examples/showcases/the-sticking-point.json)

Tom Mudd’s Max instrument couples eight Duffing oscillators with resonant filter banks. Its controls let a player vary the force and damping and retune the banks while they ring. This score uses independent instances of the SuperCollider port with the `gutterBody` voice. The heel excites the model with a brief impact, while the bow feeds it sustained friction. In **Slip**, the lip answers on the right with an airy attack that settles into pitch. Lower its entry-cell `focus` toward zero to hear the air throughout the note. The **bow** and **wire** playheads keep their oscillators running between pitch changes. The other rows open and release a fresh gate for each stroke. [Original Max instrument](https://github.com/tommmmudd/guttersynthesis) · [boustro voice and controls](examples/synthdefs/collections/gutter/README.md)

To hear what forcing does, start **Back pressure** in Arrangement, then change the bow’s entry cell from `pressure = 1.65` to `pressure = 0.48` and restart the section. The pitches stay fixed for the comparison. To hear the body resonances move against the pitched bank, start **Slip**, solo the wire by disabling the other two parts in that occurrence, and follow its `spread` value toward zero.

## Bell Siphon

Open **File → Examples → Full pieces → Bell Siphon** for the refrain version of *Iron Current*. The GutterSynth breath opens with C♯–E–G♯–G♯, then A–G♯–E–C♯ in the same rhythm. Under it the overdriven Hotrod 309 and 303 approach G♯ through G. The transport runs at 88 BPM. At 0:22 the two-step enters at a 176 BPM feel and a brighter 309 takes up the tune. The sub-bass plays in its gaps. At 2:00, **Glass current** lifts the melody an octave over the choir. Galdr’s Funeral Organ and Frozen Choir sustain the harmony. The faster lines use Hotrod 309 with separate filter, drive and envelope settings.

From 3:27, **Press** and **Release** exchange two bars at a time. The third reply takes the refrain up an octave into **Confluence** at 4:00. **Silt** stretches it to twice its length, with a final D over the low C♯. In Grid, select the `bell` and `siphon` playheads to follow the accelerating mallet and slowing 303 through the same eight pitches from the row named `shared_line`. Their first Arrangement `cfg` value sets the handoff. [Editable score](examples/showcases/bell-siphon.json)

**Small Hall** and **Concert Hall** are stereo NHHall send returns. The first gives percussion a quick, dense tail. The second gives sustained notes a slower bloom. Set bass and midrange decay independently in seconds, for example `fx(\concertHall, bassDecay:5, midDecay:3)`. Both use a fully wet bus, with the dry signal retained on the instrument lane.

Hear Small Hall on the pawl in **The Sticking Point → Teeth engage** and Concert Hall on the bow in **Runout**. In **Bell Siphon**, the choir first feeds Concert Hall in **Glass current**, then opens into a longer decay in **Silt**. In **Copper Return**, compare the two **Pressure** occurrences for the change in snare and clap space.

## Sample the grid

Open **File → Examples → Sampling → Three Speeds · Grid sampler**. The top row records a two-beat melody. The bottom row replays the actual stereo capture at its original speed, an octave up in one beat, then an octave down over four beats. In any project, the Cell editor’s **Audio sampling** templates insert the recording and replay instructions.

## First Reverb

Open **File → Examples → Modulation and effects → First Reverb · Dry and wet**. Press Play. The same two snare hits repeat every bar. The first bar is dry. The second feeds Small Hall, and the gap after the second hit exposes its tail. In Grid, edit the send in cell (3, 0) from 0.7 to 0.25 and commit it to hear a subtler room.

To set this up in your own score, choose **Effects → Add Small Hall · NHHall…**, accept the name `smallHall`, and put `send(\smallHall, 0.7)` in a cell before a note on the same playhead. A later `send(\smallHall, 0)` closes the feed and lets the tail decay.

## Vacancy Light

Open **File → Examples → Full pieces → Vacancy Light**. A struck Gutter hook, Galdr keys and a sliding 303 move from a sparse opening into a broken drum groove across 128 bars at 120 BPM. In Arrangement, the instrument rows set or fade the sends. The seven **FX_** rows below them change the named return parameters at section boundaries. Double-click a cell to edit it.

The separate **Vacancy Light · Hall comparison** example switches the desk bell to Concert Hall in **Empty pool** and adds Small Hall to the snare break in **Service stairs**. Select the same sections in the seven-return original for comparison.

At **Vacancy light** (1:04) all seven returns carry audio together. At **Empty pool** (1:36) the drums fall away, the choir's right channel shifts up an octave and the desk bell feeds a longer hall. **Service stairs** (2:08) brings the compressed break forward with a downward frequency shift on the hats. The last four bars give the organ and hall the final cadence. [Editable score](examples/showcases/vacancy-light.json)

## False Landing

Open **File → Examples → Full pieces → False Landing**. The struck Gutter plays a two-bar hook from the first downbeat. Tap F twice, climb through A♭ to a long C, then answer C–A♭–G–F in the same rhythm. The first two statements have just the mallet and drums. At 1:57 the Galdr organ doubles the mallet and the 303 answers an octave below. Each mallet strike shares a kick, snare or hi-hat with the 180 BPM breakbeat. The transport stays at 90 BPM.

At 2:29 the bowed Gutter moves forward and the organ takes a chromatic detour in **Suspended span**. The second refrain compresses the hook and leaves room for the `aftertone` organ’s descending answer at 3:49. At 4:16 the 303 picks up the opening rhythm on the offbeat. **Full throw** hands it back to the organ over pitched Gutter rolls and snare triplets. In the last two bars the opening hook returns once more, holding back the final F until it lands with the kick at 5:40.

In **Inside rail**, the snare and struck Gutter feed **Break Smash** hardest. The kick feeds it lightly and the hats just brush the detector. The snare’s arrangement cell sets an 83 ms release for the pickup. Change `release:0.083` to `release:0.167` to hear a longer swell. **Wrong foot** closes all four sends. For other scores, choose **Effects → Add Break Smash…** and use the suggested name `smash`.

In **Inside rail**, listen just before the barline at beat 128. The final three-stroke Gutter pickup excites **Tuned Body** on the riff's current root. Its return rings across the downbeat. The send and tuning cells are on the **spring** row.

In Arrangement, the first two lists in `striker`’s `warp` cell give the eight step lengths for its outward and return passes. Each unit is a sixteenth note at the transport tempo. The last value in the mallet’s entry sets its output gain. In **Chalk mark**, it lowers the riff by 6 dB. For the organ and 303, the first two values are total pass durations in beats. The next value sets the starting level, ending level and four gain multipliers, one per four-bar phrase. In Grid, the `skin`, `wire` and `spring` rows contain the snare, hi-hat and mallet ratchets. The last value in `spring`’s `coil` entry selects the same pickup pattern as the snare. [Editable score](examples/showcases/false-landing.json)

## Trapdoor

Open **File → Examples → Routing and flows → Trapdoor** for a piece of 2:22 at 122 BPM that has no arrangement. Its form is written in the Grid. Six playheads start on their own set-up rows, then drop through named rows when a question comes true. At beat 96, `if(t == 384 || t == 768, { jump(lift) })` sends the choir from `verse` to `lift`. The bass drops from `roots` to `climb` and the melody from `call` to `soar` on the same beat. The drums leave at beat 128 and return at 160. The second chorus lasts twice as long.

Smaller choices use chance. Every fourth bar the drums flip a coin between two fills, `roll` and `tumble`. The melody answers itself with `rise` or `settle`. These are flows without a length, so each returns when its row runs out. Keep a new fill to four beats, or the drums will miss their next exit. The hats and the plucked part jump to `flutter` and `glint`, which jump back.

Turn on **Follow** for the melody and watch it move. To change the form, edit the numbers in the `if` cells: `t` counts quarter-beats, so 384 is beat 96. Change the melody, bass, choir and pluck together, or let one part arrive late. [Editable score](examples/showcases/trapdoor.json)

## Vinegar Engine

Open **File → Examples → Full pieces → Vinegar Engine** for an acid track with chopped breakbeats at 152 BPM. The kick, snare and hats play a two-bar break in **Cut the plate**. The `spool` part records the second pass as `\plate`, and nearly every break after that is cut from the recording. The slices are reordered, reversed, slowed down and repeated as rolls. No outside samples are used.

Two sliding 303s run over the breaks. `vinegar` carries the line and `solvent` answers with a higher squeal. The instrument cells in Arrangement hold the filter ramps, so change `to:2600` in the last **Vinegar engine** section to hear how far it opens. **Soft hands** leaves the breaks out for a slow tune, and **Wrong speed** plays them at about half speed.

The 303 lines and drum patterns are written with `steps(…)` in the first rows below the parts. The rows under them hold the cuts. Try changing the slice order in one `chop` cell. Play the piece from the start, because the later breaks need the recording made in the opening.

## Acid techno instruments

Choose demo **05 Acid Circuit** for a 126 BPM 303 quartet. Each row has its own playhead. Choose a voice under **Instruments → Acid presets** to open it in the browser. Double-click to audition, then choose **Add to project**. Choose **accent303** for a MIDI-pitched monophonic bass with independent attack, accent and glide. The bank also includes kick808, cymbal808, sosTom and fmBass. The kick’s primary value sets its filter harmonic, the clap’s sets pan, and the hat’s sets filter frequency in Hz. Use **Save As…** to make a portable copy. The bank includes editable SuperCollider sources, compiled definitions, control mappings and source credits. [Instrument notes](examples/synthdefs/acid/README.md)

## Included instruments

**Instruments → Browse and Audition…** has 42 standard voices across three banks. Filter by bank or instrument name, double-click to play its example phrase at the open score’s tempo, then choose **Add to project**. Select an installed voice and open **Use note in cell** to put one of its audition steps into the selected grid cell as a draft. The step includes the instrument, timing and articulation. Choose **Commit** to apply it. Each bank also has an **Add … Instrument** command in the Audio menu. Project-specific mappings appear under **Project**. First Steps and new projects use a scale-degree mapping named `glass` on the Acid bank’s Hotrod 309.

| Bank | Voices | Sequencer behaviour |
| --- | ---: | --- |
| Acid | 13 | The two persistent 303s keep pitch and accent history between steps. Their previews glide through a note with `hit:0`. The snare, clap and hat previews include a three-stroke ratchet. |
| GutterSynth | 2 | Use `hold` to gate a strike or sustain a rub. Both voices support native gain ramps and sample-offset note starts. |
| Galdr | 27 | The base synth and 26 patches follow song BPM for synced effects and modulation. Each chord tone or ratchet stroke starts its own gated voice. All support native gain ramps and sample-offset note starts. |

For a three-stroke Gutter figure, try `note(48, hits:3, step:1/2, hardness:[0.3,0.6,0.9], amp:[0.10,0.06,0.08])` on a `gutterBody` playhead. To swell a Galdr chord, place `ramp(\amp, from:0, to:0.12, beats:2)` immediately before `note([48,55,63], hold:3, step:4)`. The synth renders the fade between sequencer events. If you fade a Galdr note’s `amp` to 0, its echo and reverb die away naturally. Fade the part with `gain(-90, beats: 1/8)` to silence them too.

All 42 examples use the standard Acid, GutterSynth and Galdr instruments. **Full pieces** includes **Slip Casting**, **The Kite String** and **Rooms Left Lit** with new parts voiced for these banks. A portable project carries its own compiled voices. Additional definitions can be opened with **Instruments → Import SynthDefs…**.

## GutterSynth

Find **GutterSynth** in **Instruments → Browse and Audition…** and choose **Add to project**. Choose `gutterBody` for a struck or rubbed resonator, or `gutterSynth` for continuous internal forcing. Both voices use the native GutterSynth plugin. MIDI pitch tunes the resonances and the note’s hold opens its gate. Try `note(55, instrument: \gutterSynth, hold: 2, gamma: 1.2, spread: 0.06)`. [GutterSynth controls and source](examples/synthdefs/collections/gutter/README.md)

## Galdr

**File → Examples → Full pieces → Cover Charge** opens a 132-bar piece in 4/4 at 116 BPM. Walking finger bass and offbeat Galdr organ chords introduce a swung F–C–D♭–C horn phrase. At 1:56, the phrase drops into the low register as a straight, double-kick riff. Listen for the 303 answering its semitone turn and for the alternation between blasts and backbeats in **House takes all**. [Editable score](examples/showcases/cover-charge.json)

**File → Examples → Full pieces → Soundings Under Glass** opens a 172-bar piece in 6/8 for Galdr voices, acid drums and 303. Count two dotted-quarter pulses per bar at 78 BPM. Buzzsaw Wall states E–G–F♯–E. The 303 enters at 0:31 in **Hairline** with a B-to-E slide. **Silver wire** gives it a melodic chorus over walking bass. In **Over the edge**, guitar and lead double the riff two octaves apart, and the 303 answers with octave slides. **Hair trigger** fits pitched drum rolls into the rests between those slides. [Editable score](examples/showcases/soundings-under-glass.json)

Open **Instruments → Browse and Audition…** and search for **Galdr**. Double-click to hear a patch and choose **Add to project**. Try `galdrTundraBass` for the driven sub bass, `galdrFrozenChoir` for the vowel filter or `galdrBuzzsawWall` for the wide unison riff. The Apple Silicon app includes the native oscillators and granular layer. [Patch controls and SuperCollider setup](examples/synthdefs/collections/galdr/README.md)

**Preview a playhead with another sound.** Select a playhead in Grid, open **Instruments → Browse and Audition…**, select a candidate voice and click **Preview playhead**. The preview uses the preceding bar when it contains notes from that playhead. Otherwise it finds the first bar with notes at or after the selected Arrangement section (the first 64 beats for an unarranged grid). The preview preserves note timing, pitch and shared controls such as accent and slide. For a pitched-to-percussion preview it uses the percussion voice’s primary default. A percussion-to-pitched preview uses middle C. The project’s instrument assignment stays intact.

**Write a control into a cell.** Select the destination cell and a playhead in Grid. Its inspector lists the instrument’s mapped control names. Choose a control and **Set…** for a value, or **Ramp…** for a start value, target and duration in beats. The editor checks the mapping’s bounds and offers ramps for continuous controls on gated or persistent voices. Review the generated instruction and press **Commit** to replace the cell, or **Revert** to keep its existing instruction.

## Try your own SynthDefs

1. Choose **Instruments → Import SynthDefs…** and select one or more compiled `.scsyndef` files in Finder. If the instrument browser is already open, use **Open SynthDefs…**.
2. Double-click a voice to hear a short phrase, or enter a primary value and choose **Play selected** to hear one note. **Play all** steps through the visible list. **Opened files only** lets you compare the files you picked.
3. Choose **Add to project** for the voices you want. Assign one to a playhead or use its binding name in a cell, for example `note(60, instrument: \myLead)` for a MIDI-mapped voice. Saving a `.boustro` project includes the compiled instruments.

boustro reuses the mapping for a recognised SynthDef. For new voices it suggests a pitch control, gate behaviour and parameter names from the compiled file. Use **Edit mapping…** to change them and audition again before adding. Starting from a SuperCollider source file? Evaluate the instrument’s `SynthDef(...).writeDefFile` in SuperCollider, then open the generated file in boustro. Each file should contain one version 2 SynthDef.

## Full demo: Copper Return

**Full pieces → Shear Register** opens a 149-bar electronic piece at 146 BPM. Eleven playheads move through nineteen sections. The kick stretches the end of its loop while the hat shifts its gaps and the bass changes pitches against both. Listen for the triplet ratchet in **Proof load**, the exposed low voice in **Below grade**, and the final **Shear** where the bass accelerates against the returning servo. The rhythm comes apart over **Spin down**, leaving a few isolated strikes before **Latch** closes the piece.

Choose **Arrangement and composition → Copper Return** for a 48-bar acid track at 138 BPM. The **coil** bass on row 1 uses **accent303**. Open **View → Arrangement** to see its ten sections.

- In **Contact**, the silent scribe on row 0 rewrites the bass pitch and filter cutoff on row 1 every bar. Listen to the repeated C and the octave rise. In **Contact** each gets a fresh attack. In **Call** the rise becomes a legato slide.
- In **Call**, row 6 plays a four-beat phrase. At the start of **Negative space**, row 7 captures the preceding bar, reverses its time columns and repeats it four times. The kick drops out beneath the answer, exposing the bass’s slower, accented slides.
- **Pressure** at bar 21 opens with a low C that slides up to G on the same 303 voice. The filter sweeps from 350 to 3,200 Hz over four bars and keeps moving between attacks as the riff returns. After **Bleed**, **Pressure** at bar 29 takes twelve bars to make the same climb. Two bars in, the first sweep has reached 1,775 Hz and the second only 825 Hz. Select either header and click **Play from Selected Section** to compare them.
- **Afterimage** recalls a second live capture. **Last voltage** leaves one low lead and an octave response to ring out.

Choose **Save As…** for an editable copy with its SynthDefs. **Export Stereo WAV…** defaults to the full 192 beats.

### Optional Copper Return variation

Open **Harmony and interaction → Copper Return · Phrase Answers**. Playhead 0 plays six snare strokes per bar. In **Negative space** (bar 3), playhead 1 takes the last bar of snare and plays one gated G from the first stroke through the last release. In **Afterimage** (bar 7), it borrows the six onsets and amplitudes for a four-pitch melodic cycle. Double-click either section’s answer cell in Arrangement to edit the relationship.

Use **Phrase → Capture Phrase…** after beat 8. Choose playhead 0, beats 4 to 8, then **Phrase → Inspect Phrase Events…**. The snare expresses stroke strength through Amp.

## Four-direction demo: Switchback

Open **Routing and flows → Switchback**. In **Grid**, choose playhead **0** and enable **Follow**. Its bass enters in bar 5. Read across the top edge to the down arrow, then watch the junction at **(4, 2)**: it either turns left through the short answer or continues down to the longer, higher answer before returning up the left edge. Both routes spend time on notes in all four directions. Playhead **1** travels counterclockwise, and playhead **2** sequences kick, hat, snare and clap on a separate clockwise circuit. **Arrangement** shows the seven sections and the final handoff to a two-note cadence.

## Arrange a song

Open **Arrangement and composition → Acid Song** for a 40-bar arrangement at 136 BPM. The intro runs eight bars, build eight, break four, drop sixteen and outro four.

**Grid**, **Arrangement** and **Flows** are tabs in the main window. Songs normally open in Arrangement and pattern projects open in Grid. Choose a tab from the **View** menu or use **⌘1 / ⌘2 / ⌘3** on macOS and **Ctrl+1 / Ctrl+2 / Ctrl+3** elsewhere. All three views share transport and the audible beat. Switching views preserves playback and the current grid draft.

In **Grid**, a score too big for the window opens at a readable size. The names on the left give the section and part that play each row, or the playhead that starts there, and the coloured line above the cells shows how far that passage runs. **Fit** shows the whole score, with each cell in the colour of the part that plays it and rests darker. Double-click anywhere in that overview to read it up close. Scroll to move around. Pitch colours follow the Scriabin wheel. A dash marks a rest, a dot marks a raw percussion trigger on a narrow cell, `≔` marks a variable assignment and `=` marks a parameter change. A numbered playhead badge shows its direction of travel. Zoom in for note names and timing details, or select a cell to read its full instruction in the editor. On tape cells, ✂ lists the slices in order, **Roll** repeats one, ◀ plays backwards and ● records.

In **Arrangement**, each column is a section scaled to its duration and each row is a playhead. Click a header to select a section. The bar above the timeline gives its full name and first bar. Names of narrow sections run upward, and rows shrink to show more parts. A coloured block means the part plays in that section. A paler block has no code of its own, and a small dot marks code in a part that is switched off. Zoom in to see what each block plays. Click a part cell to see its code under the timeline, one instruction per line. To edit it, click in the code, double-click the cell or press Return. Start a new line, or type a semicolon, between instructions. Mistakes are explained as you type. **Apply** (**⌘Return**, or **Ctrl+Return** elsewhere) puts the code in the score and **Revert** discards your changes. **Play from Selected Section** and Save apply the code first. Clear **Play this part** to leave the part out. Choose **Every use of this scene** to edit the shared cell, or **This section only** to override it in one column. A gold corner marks an override, and **Remove Override** returns to the shared cell. **Move to Right** puts the code beside the timeline and **Move Below** brings it back. boustro remembers the position. Drag the divider to resize it. Shift-click toggles the displayed cell at its current scope. A running part executes its instruction once each time the named scene begins, before its next grid instruction. For example, put `set(step: 1/2)` in the bass row of a breakdown and `set(step: 1/4)` in the following scene to bring it back up to speed. Arrows, local assignments, `turn`, `branch`, `use` and timed `flow` routes are also supported. A blank entry preserves the ordinary scene behavior. Use the section controls to add, edit, duplicate, reorder or remove occurrences. The red line tracks playback. Use **Fit song**, **2×** or **4×** to inspect the timeline. Arrangement edits reset playback to beat zero.

To hear a change in context, select its section header and click **Play from Selected Section** at the foot of the timeline. boustro silently runs the preceding score to reconstruct the evolving grid, playheads and captured phrases. Playback counts in one bar, then continues from that occurrence through the rest of the song. Toggle **Playback → One-bar count-in** to start directly on the downbeat.

Try these cells in the bundled songs:

| Song | Cell to inspect | What to listen for |
| --- | --- | --- |
| Acid Song | **Break → 0** and **Drop → 0** | The 303 stretches to half-beat steps in the break. The drop restores quarter-beat steps and opens the filter. |
| Copper Return | **Pressure → 1** | A two-beat flow visits row 11. Cell (0, 11) sets the slide time to 0.1 seconds in the first Pressure and 0.3 in the second. Cell (1, 11) starts a cutoff ramp lasting the whole section. The last two pickup cells sound the C and its legato G. |
| Switchback | **Open circuit → 0** and **Outer rail → 0** | The four-direction bass circuit keeps its route while the section changes its default cutoff from 360 to 1250 Hz. |

**View → Arrangement** opens the Arrangement tab. Choose **Edit Song…** there for bulk editing. Each scene line names a set of playhead IDs, for example `Build = 0 4 7`. Each timeline line gives a scene and its duration in bars, for example `Build = 8`. Lines play in order and can repeat a scene. Set beats per bar explicitly. Fractional bars are supported. An empty scene plays silence for its duration. Applying changes starts the authored score at beat zero. Clear both lists to return to pattern playback.

At a boundary, newly included parts start at their declared cell with fresh local state. Parts shared by adjacent scenes keep their clock, position, variables and voices. Leaving parts cancel queued onsets and release their gated and persistent voices; one-shot sounds finish naturally. The evolved grid carries across the entire song. The transport shows the current scene and finishes at the final beat. Press Play to replay from beat zero.

Save As preserves the arrangement in the portable project. CLI trace and play default to the full length of an arranged score. Stereo WAV export defaults to the same duration plus the chosen release tail.

## Start a new piece

- **File → New Project** opens an empty grid with one note. **File → New from Starter** opens a small loop to build on: **Beat**, **Acid Line**, **Chords and Bass** or **Ambient**. Every part is an ordinary row of cells. The last three set their key in one `harmony` cell, so changing that cell moves the pitched parts together.
- **Score → Add Part…** opens the instrument browser. Choose a voice and click **Add part**. boustro adds the instrument, a playhead on the next free row and a short pattern suited to that voice. The grid grows when it needs to. If the score has a shared harmony, a pitched part follows it. If playheads cross between rows, the new part gets a sequence of its own that they never enter. In an arranged song, the part joins every section. Imported SynthDefs start with one plain note.
- **Score → Make Song from Grid…** turns a loop into an intro, main, break, main and outro. Kick, snare, clap, toms and bass wait for the main section, and the break drops the drums. When that would leave nothing out, the opening takes the first half of the parts and the break takes the second half. Parts that set the harmony, a modulator or a groove play throughout. Set a length to 0 to leave a section out, then edit the result in **Arrangement**.

**Edit → Undo Grid Edit** reverses either step as a whole, and keeps other changes made since. Each step returns playback to beat zero.

## Create and move a project

1. Choose **File → New Project**. The 8 × 4 grid opens with one playhead and the source of its first cell, `note(0)`, selected.
2. Type `note([0, 2, 4])` and press **Play**. Play commits the inspector edit and starts the chord at beat zero.
3. Choose **File → Save As…** and name the project. boustro creates a new `.boustro` folder containing `project.json` and copies of the required compiled SynthDefs. **File → Save** updates the score in that folder.
4. Choose **File → Move Project…** and select the destination parent folder. To reopen it, use **File → Open Project Folder…** and select the moved `.boustro` folder. **File → Open…** also accepts individual JSON projects and snapshots.

## Compose and export in the editor

| Action | Where to find it |
|---|---|
| Resize the score | **Score → Resize Grid…** sets the column and row counts. Cells keep their coordinates, and a full-grid `main` sequence follows the new edges. Other sequence frames and named regions retain their bounds. |
| Add a performer or silent writer | Select a start cell, then **Score → Playheads → Add Playhead…**. Set its coordinates, direction, sequence, instrument and output. A silent head still executes code and contributes logical events to capture. |
| Remove a playhead | **Score → Playheads → Remove Selected Playhead…** pauses playback on confirmation and removes that head and its pending notes. You can remove the last head and add another later. |
| Duplicate a playhead | **Score → Playheads → Duplicate Selected Playhead** pauses playback and selects a new ID. The copy starts at the authored coordinates with the same direction, sequence, instrument and output, and fresh runtime state. |
| Edit a playhead | Choose its ID, then **Score → Playheads → Edit Selected Playhead…**. Applying pauses playback and restarts that head at its edited start cell on the current beat. |
| Create a sequence | Select its rectangle, then choose **Score → Sequences → Create Sequence from Selection…**. Choose **Score → Playheads → Assign to Sequence…** and pick the sequence from the list. Changing the assignment pauses playback and keeps the playhead at its current cell. |
| Copy a sequence | Select the destination cell, then choose **Score → Sequences → Copy Sequence to Cell…**. Pick the source, name the copy, and confirm its top-left coordinates. The copy replaces the cells in its destination rectangle. |
| Name a region | Drag across cells, then choose **Score → Regions → Name Selected Region…**. Use the name in code, for example `p = motif.duplicate()`. Save the project to retain its bounds. |
| Move or resize a named region | Select the new rectangle, choose **Score → Regions → Redefine Region from Selection…**, then pick the existing name. Code using that name reads the new bounds on its next evaluation. |
| Change sequence bounds | Select the new rectangle and choose **Score → Sequences → Redefine Sequence from Selection…**. Assigned playheads keep the sequence name. |
| Select the whole score | **Edit → Select Entire Grid** selects every cell at the current grid dimensions. |
| Paste at a cell | **Edit → Paste at Active Cell** uses the active cell as the top-left corner of the copied rectangle. The whole rectangle must fit. |
| Cut a passage | **Edit → Cut Rectangle** copies the current grid contents to boustro’s clipboard and clears the selection as one undoable edit. Undo restores the source and keeps the copy available. |
| Clear a passage | **Edit → Clear Rectangle** clears the selected cells as one undoable grid edit. |
| Reverse row order | **Edit → Mirror Rows** swaps the top and bottom rows of the selection, preserving the order of cells within each row. |
| Select a sequence | **Score → Sequences → Select Sequence…** selects the sequence’s full rectangle for copying or editing. The picker opens on the selected playhead’s sequence. |
| Recall a named region | **Score → Regions → Select Named Region…** selects its full rectangle, brings its first cell into view and turns off playhead following. |
| Import an instrument | Choose **Instruments → Import SynthDefs…**, preview a file, then choose **Add to project**. [Trying your own SynthDefs](#try-your-own-synthdefs) |
| Capture a phrase | After the source has generated four beats, choose **Phrase → Capture Phrase…**. Select the playhead, start and exclusive end beats, and column span. **Audition Phrase** and **Audition Mirrored Phrase** play that snapshot in an independent synth group while the score continues. Mirroring reverses columns and retains offsets and holds. |
| Convert a row to a phrase | Select notes and rests with fixed values in one row, then choose **Phrase → Convert Row to Phrase…** and name the phrase. The first cell plays it, the second holds its definition and the others are cleared. The selected playhead's direction sets the reading order. A row with any other instruction is refused, and the message names the cell. One undo restores the row. |
| Use a written phrase | Select a cell that defines or plays a phrase. **Inspect Phrase Events…**, **Audition Phrase**, **Audition Mirrored Phrase**, **Save Phrase as Project…** and **Export Phrase as WAV…** then use that phrase, with the selected playhead's instrument and settings. With any other cell selected, they use the latest capture. |
| Edit a captured phrase | **Phrase → Edit Captured Phrase…** trims by column, optionally reverses the selected columns, then repeats the result. Each edit applies to the current variation. **Undo Phrase Edit** and **Redo Phrase Edit** step through up to 16 changes to the current capture independently of grid edits. **Restore Original Capture** recalls the most recent capture. |
| Render a phrase | **Phrase → Export Phrase as WAV…** renders one pass of the current variation with its holds and the chosen release tail. |
| Save a captured phrase | **Phrase → Save Phrase as Project…** writes a portable, looping .boustro score with one editable row per lane and the required SynthDefs. Silent source lanes become audible, as in phrase audition. |
| Render stereo audio | **File → Export Stereo WAV…** renders a fresh performance from the authored project and seed using scsynth offline. Choose the beat range, sample rate and release-tail seconds. The file includes sound carried into the range, holds crossing its end and the chosen decay time after the last scheduled release. Increase the tail for long one-shots or reverb. Output is stereo 16-bit PCM. |

Shrinking removes empty space at the right and bottom. If the new edges would cut off an authored or live instruction, a playhead or its start, a fixed frame, a named region, a pending edit, or a live address held in a variable, the editor identifies the conflict and keeps the original dimensions. Grid-edit history is cleared only if it refers to removed cells. Movement wraps at the new edges. Coordinate expressions in your code retain their original values.

## Run from source

From this directory, use Python 3.9 or later. The editor requires Tkinter. The project runs directly from source with the Python standard library.

```sh
python3 -m boustro
python3 -m boustro trace examples/melody.json --beats 9/4
python3 -m boustro play examples/overlap.json --beats 8
```

The first command opens the editor with First Steps. Press **Play** to start the private audio server and hear it. Choose **Playback → Silent playback** to inspect the score silently. The second command prints one JSON record per event in the half-open beat window. The third starts a private sound server and closes it after playback.

Install SuperCollider for audio. boustro searches for `scsynth` on PATH and in the standard macOS application bundle. Private playback chooses 64-sample blocks for projects using Galdr or GutterSynth and one sample for other projects. Use `--block-size` to override it. The CLI accepts `--scsynth /path/to/scsynth` or `--connect 57110` for an existing local server. On Windows, use `py -3` in place of `python3` and put the SuperCollider installation directory on PATH.

The compiled stereo fixture is included. To rebuild it with SuperCollider’s language executable, run the following from the repository root.

```sh
sclang -D examples/synthdefs/compile.scd
```

## A self-editing program

Open `examples/melody.json`. The top row points right, plays a degree, and turns down. The bottom row turns left, rewrites the degree using the current tick, and returns the head to the top row. Every arrow and rewrite between two notes happens at the same logical beat.

| Onset in beats | 0 | ¼ | ½ | ¾ | 1 | 1¼ | 1½ | 1¾ | 2 |
|---|---|---|---|---|---|---|---|---|---|
| Degree | 0 | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 0 |

Select the note and enter `note([0, 2, 4], hold: 1)` to emit a chord. The bottom-row writer changes its degree again on the next lap. Pause or edit the writer to keep the chord.

## Language

To learn the language step by step, start with [the guide](GUIDE.md). This section is a summary.

Each line below is a complete cell. A program places those cells at explicit coordinates. Decimal numbers and divisions retain exact fractions. Final synth controls convert to floats at dispatch.

```text
pitch = (t * 3) % 7
note(pitch, step: 1/3, hold: 1)
emit([0, 2, 4], amp: 0.1)
wait(2)
branch(t % 8 == 0, \down, \right)
if(t % 8 == 0, { note(7) }, { note(0) })
cell(1, 0).set(\degree, pitch)
cell(1, 0).replace({ note(t % 8) })
```

`beat` is the executing head’s beat. `t` is its floor-divided tick number. `set` on a cell freezes a calculated argument. A quoted replacement resolves its variables when a head next executes it. Local addresses use the head’s assigned frame, `world.cell` uses world coordinates, and `here.offset` starts at the executing instruction. Only playhead movement wraps.

**Rhythmic counter resets.** Put these two cells in a looping row on a MIDI-pitched playhead with a quarter-beat tick. The five-note pattern gets a 50% chance to restart every two beats, against a steady sixteenth-note pulse.

| Cell | Instruction |
| --- | --- |
| 0 | `resetCounter(\t, every: 2, chance: 1/2)` |
| 1 | `note([36, 43, 39, 46, 41][t % 5], step: 1/4)` |

Leave out `chance` for a guaranteed reset. A reset applies before the note on the boundary. Revisiting the setup cell keeps the existing pulse. Use `cancelReset(\t)` to stop further resets. For your own counters, initialise a numeric local once (for example `visits = 0`) and use its name, as in `resetCounter(\visits, every: 3/2)`. See [counter reset timing](LANGUAGE.md#counter-resets) for how the flow and section clocks behave.

In an arrangement, **`sectionBeat`** counts beats from the start of the current occurrence, **`sectionLength`** gives its duration in beats, and **`sectionProgress`** is their ratio. Entry cells see zero elapsed beats and zero progress. A grid note samples these values when its cell runs, so put a filter rise on the note itself to hear it change across a section. These read-only names require an active section.

### Timed flows

Open **File → Examples → Routing and flows → Timed Flows**. The four calls on the top row play the same melody forwards and backwards, then read a column down and up. To write your own, choose **Use template… → Routing → Timed flow** or **Accelerating flow** in the cell editor, then choose an arrow. You can edit the starting cell, direction and duration before committing.

Open **File → Examples → Routing and flows → Compass Rose · Four-way flows** to start in the dedicated **Flows** tab. Over eight bars at 120 BPM, the Hotrod 309 plays around a square clockwise, then retraces the notes counterclockwise with alternating speed curves. Select a grid launch to preview its entry and direction. During playback, the map shows the paths being heard and the table shows each active playhead’s current cell and return beat. [Editable score](examples/showcases/compass-rose.json)

In **Grid**, **Flows** is on by default. Flow instructions have a teal background. Select one to see a dashed link to its starting cell and an arrow for its initial direction. The preview can resolve place names, literal world addresses, offsets from the selected cell and local addresses in the selected playhead’s sequence.

During playback, a diamond marks the entry. Each playhead tints the cells it has visited and connects them with a solid line in its own colour. The stronger outline and directional arrow mark its current cell. The line follows actual turns and breaks at wrapping grid edges. A strip along the calling cell shows elapsed time, with timing marks for speed curves when there is room. Flows launched by an Arrangement cell show the strip at their grid entry. Computed addresses appear as soon as their flow runs. Pause to inspect a route or untick **Flows** to hide the overlay and its key.

Open **File → Examples → Routing and flows → Borrowed Seconds · Variable-speed flow**. Listen to the eight-note melody against the steady kick. The first pass gathers speed from its opening D to its final D. At 0:04.29 the answering pass begins quickly and slows down. The Hotrod 309 filter opens according to `flowProgress` on both passes, while `accents[flowStep]` keeps each accent on its written note. The clap keeps beats two and four, with an extra quiet hit that changes position every four bars as its mask rotates. Grid cells (1, 0) and (2, 0) call the same route with opposite curves. In Arrangement, `travel` sets the length of a pass, from eight beats down to two and back. [Editable score](examples/showcases/borrowed-seconds.json)

```text
answer: note(4)
flow(answer, 2)
flow(from: cell(2, 1), direction: \left, beats: 3/2)
```

Write a name and a colon in front of an instruction to name its cell. `flow(answer, 2)` then starts there, heads right and returns after two beats. Without a length, `flow(answer)` plays the passage once and returns at the first empty cell. `jump(answer)` goes there and stays. The name appears in the Grid and moves with the cell when you cut and paste it. **Score → Places → Name This Place…** names the selected cell and can replace its coordinates throughout the score. **Rename Place…** changes a name everywhere it is used. A copied cell leaves the name with the original.

The last line uses a local address instead. The playhead starts at local cell (2, 1) on this beat and heads left. After exactly 1½ beats, it resumes at the cell following the call in its original direction. The route uses the rhythm written in the visited cells. It can turn, wrap, change instruments or rewrite the grid. A long wait ends at the return beat, and a note struck before the return keeps its hold.

Add `curve: \accelerate` to shorten the gaps as a pass unfolds, or `curve: \decelerate` to lengthen them. To draw your own timing, try `curve: [3, 1]`. This gives the first half of the written rhythm three quarters of the available time, leaving one quarter for the second half. The same curve shapes steps, rests, ratchets and note holds.

Use `world.cell(x, y)` for an absolute start or `here.offset(dx, dy)` for a relative one. In an Arrangement entry, try `flow(column, \down, sectionLength)` to read a named column for the entire section. The next section can select another route on its downbeat.

### Transposing cells

Choose **Use template… → Notes and rhythm → Transposed note** in the cell editor, or wrap any instruction in `transpose`. On a MIDI voice, `transpose(7, { note(60) })` plays G4. Use a negative interval to shift down or a fractional interval such as `1/2` for a quarter-tone.

```text
world.cell(3, 2).transpose(-12)
transpose(7, { flow(world.cell(1, 1), \right, 4) })
```

The first instruction lowers the addressed cell by an octave for future visits. The second raises one pass of the flow by a fifth. When the playhead returns, it resumes at its previous pitch. Both forms preserve the rhythm.

### Ratchets

Choose **Use template… → Notes and rhythm → Ratchet** in the cell editor, or enter this on a `snare309` playhead:

```text
note(49, step:1/4, hits:3, amp:[0.14, 0.09, 0.06])
```

This plays three strokes at offsets 0, 1/12 and 1/6 of a beat. The next cell runs at 1/4 beat. Use `hits:5, amp:0.1` for five even strokes in the same space. The count accepts a positive integer expression. Each stroke uses the usual note hold, so a gated instrument can overlap strokes. Specify a shorter `hold` for separation.

A scalar instrument control applies to every stroke. A list supplies one value per stroke and must match the hit count. A pitch array still plays a chord on each stroke. On the persistent 303, try playing a low note and following it with `note(48, step:1/2, hits:3, slide:0.15, hit:[0,1,0], accent:[1,0,1])`. The first stroke glides up under an accent, the middle stroke retriggers the filter, and the last accents the held pitch. A legacy binding that already exposes a control named `hits` keeps that mapping; use a different alias for that synth control to enable note subdivision on the binding.

Each stroke appears separately in the captured event inspector and can drive a phrase answer. Use separate grid cells for uneven spacing or changing pitches within a roll, as in Shear Register’s **pawl** row.

| Material operation | Result |
|---|---|
| `duplicate()` | Independent immutable snapshot |
| `sliceX(start: 1, end: 3)`, `sliceY(height: 2)` | Selected strip or ordered partition |
| `[a,b].interleaveX(strip: 2)`, `[a,b].interleaveY()` | Alternating strips, retaining remainders |
| `mirror(axis: \x)` | Reversed columns, rows with `\y`, or both with `\both` |
| `repeat(x: 2, y: 3)` | Tiled material |
| `randomise(target: \pitch, amount: 50, seed: 17)` | Selected values shuffled or replaced |

Regions observe live code. Transforming one snapshots it. Use `place(patch, into: regionName)` to install a result. For music, `capture(main, start: 0, end: 4)` reads a completed onset window. `play(phrase)` schedules its events and advances by its duration. Events keep their within-column offsets and holds through structural transforms. For structural random replacement, supply compatible strip materials in `values`. Bundle replacement uses single-slot phrases. Code-cell replacement uses quoted instructions.

A receiving playhead can use a completed phrase as the rhythm for its own instrument. Each line below is a separate cell. Choose one of the two playback cells for the answer.

```text
roll = capture(backbeat, start:beat-4, end:beat)
play(roll.sustain(55))
play(roll.follow([67, 63, 70, 67], from:\amp, to:\amp, hold:1/6))
```

Both methods return a new one-row phrase of the original window length. Initial silence and an empty window keep their duration. `sustain(degree)` starts at the first onset and holds until the latest onset plus its resolved hold, including any tail beyond the window. Use a gated instrument for an audible sustained answer. `follow(degrees)` cycles its pitch list across every event in onset order, including simultaneous strokes in row and bundle order. It uses the receiver’s instrument and defaults. Optionally supply a hold in beats or copy one source control into one destination control with `from` and `to`; missing source values and out-of-range destination values report an error. Recapture on the next pass to pick up subsequent edits.

The complete grammar, instruction vocabulary and acceptance cases are in [the implementation specification](LANGUAGE.md).

## Editor

Click a cell to inspect its complete instruction. Press Enter from the grid to edit, then Control-Enter to commit. Space toggles playback. Arrow keys move the selection. Shift-arrow, Shift-click and dragging select rectangles. Control-C copies a rectangle and Control-V pastes into a selected destination with adequate capacity. The Edit menu also exposes copy, paste and transforms. For a result larger than the current selection, use a runtime `place` with a sufficiently large destination.

Use +/−, pinch or Command-scroll to zoom. Scroll, right-drag, middle-drag or Alt-arrow pans. Follow tracks the playhead selected in the inspector. Coloured identifiers, trails, onset dots and rewrite outlines refer to interpreter activity. A fault pauses its head at the offending cell. Correct the cell and press Play to resume it.

While running, manual changes queue for a tick beyond the current dispatch horizon. Paused edits commit immediately. **Restart** resets playheads on the evolved grid. **Restore** returns to the authored program, including committed manual edits. **Save As** writes the starting program, excluding runtime rewrites. **Save evolved snapshot** preserves the grid, local values, RNGs, queued edits, pending playback, capture history and logical voices. Open either format from the File menu.

### Undo and redo grid edits

Use **Edit → Undo Grid Edit** and **Redo Grid Edit** for cell commits, rectangular pastes and selection transforms. With the grid focused, use **⌘Z / ⇧⌘Z** on macOS or **Ctrl+Z / Ctrl+Shift+Z** elsewhere. In the inspector these shortcuts first edit the current text draft.

Undo cancels a pending edit before publication. For a committed edit it restores the previous authored instructions in the affected cells, including cells rewritten since then. During playback the restoration uses the editor’s scheduled beat boundary. Playhead positions, other cells and previously emitted events keep their current state. The editor remembers up to 128 actions per session. Opening, restarting or restoring a project, or instantiating a sequence, starts a fresh history.

## Execution and limits

A single interpreter owns logical state. Stable head IDs determine same-beat execution order. Structural operations read immutable values and publish completed results. A failed instruction rolls back its random draws. The default activation budget is 10,000 logical work units. Project `workLimit` accepts 32 through 100,000. Other limits include 64 playheads, 128 local names per head, 256 immediate events per activation, one million world cells and 65,536 retained events. The default capture retention is 64 beats, configurable with `retention`. These are logical work and size limits. Peak process memory depends on the Python runtime.

Projects are sparse, versioned UTF-8 JSON. See the examples for binding fields and project-relative compiled definitions. Pitch modes include scale degree, table, MIDI, frequency, ratio, equal division (`nTet`) and raw variant. Lifetime policies are `oneShot`, `gated` and `persistent`. Each server client allocates a group and node IDs in its assigned client range. Definitions load before the transport starts. Gated releases precede coincident onsets. Persistent nodes are keyed by playback lane and binding.

boustro checks each single-definition v2 instrument file against its project mapping before opening the audio device or rendering a WAV. A missing control is reported with the instrument and parameter names. Two revisions with the same internal SynthDef name can play side by side. The browser shows which mapped controls support SynthDef ramps.

WAV exports default to **one sample per processing block**. Private playback and auditions automatically choose 64-sample blocks for Galdr, GutterSynth or hall effects and one sample otherwise. Notes, ratchet strokes, curved flows, gates and persistent 303 changes use the same output-frame grid. A range export rounds positions against the full song, so cropping preserves the timing of earlier events.

The `ramp` command also works sample by sample on ordinary continuous controls in imported SynthDefs. For each active sweep boustro runs a linear envelope in scsynth and maps the sounding voices to it. It matches the bus to the input’s control or audio rate. Notes can join mid-sweep, and a released voice holds its value through the tail. Instruments with their own ramp inputs continue to run their own envelopes. [Control ramps](LANGUAGE.md#control-ramps) · [SuperCollider control mapping](https://doc.sccode.org/Reference/Server-Command-Reference.html#/n_map)

Use **Playback → Processing block size** to set **Private playback** and **WAV export** independently. Both accept 1, 8, 16, 32, 64, 128 or 256 samples. The editor remembers both choices across launches. Changing private playback disconnects a running private server. Press Play to resume. A shared scsynth keeps its own settings.

For example, use 64 samples for live playback and 1 for the final WAV. The stereo and captured phrase export dialogs both remember the last block size used for export. Changing it leaves playback alone. Larger blocks can reduce CPU load, but updates to existing nodes use the longer control period. All 42 stock voices preserve the sample offset of new notes. Gated stock voices with `i_boustroHold` can time their own releases.

While playing, boustro checks once a second that the server still answers. If it stops, playback ends with a message and Play connects again. A note from an imported SynthDef that is still sounding two minutes after its release is freed, and the status line names the instrument; give its envelope `doneAction: 2`.

When connecting to an existing scsynth, boustro reads its actual processing block size and sample rate. It uses the upper half of its assigned client partitions for ramp buses. If a partition fills, or an older shared server supplies no client partition information, additional ordinary ramps use 1/96-beat updates. The playhead inspector counts those ramps and late host sends. Hardware buffers, late packets and an instrument’s own attack, smoothing or delay can affect when you hear a change. [SuperCollider offline scheduler](https://github.com/supercollider/supercollider/blob/Version-3.14.1/server/scsynth/SC_World.cpp#L588-L645)

Transport defaults to constant project tempo and 100 ms look-ahead. Tempo editing restarts the evolved program. Pausing drains already-dispatched activity and clears the owned group. Resume recreates logical persistent and still-held gated voices. One-shot progress, envelope phase and internal SynthDef randomness cannot be reconstructed from a logical snapshot.

## Verification

The v0.1 acceptance run on Apple Silicon macOS passed 54 unit tests. The bundled CLI ran all eight example projects for eight beats each. A relocated app opened through Launch Services and produced the nine expected melody events. Its bundled scsynth started and released 32 observed synths using a zero-amplitude score. A separate offline stereo render matched the exact cropped samples of a full render, including overlapping notes and the release tail.

The native editor checks covered queued edits during silent playback, undo/redo, grid transforms, selection, follow, saving and reopening. An editor transform that exceeded the combined cost of reading, transforming, and writing its cells left the grid, pending edits and undo history intact. The app passed deep, strict signature verification after testing.

Run these checks from the project directory with a Tk-enabled Python and the macOS build dependencies available.

```sh
python3 -m unittest -q
python3 scripts/build_macos.py
python3 -m tests.smoke_macos
python3 -m tests.smoke_editor
python3 -m tests.smoke_demo_grids
python3 -m tests.smoke_demo_grids --app
python3 tests/smoke_resize.py
python3 -m tests.smoke_render
python3 -m tests.smoke_sample_timing
codesign --verify --deep --strict dist/boustro.app
```

For a live dropout check, set the dedicated BlackHole 2ch loopback device to 48 kHz and run `caffeinate -i python3 -m tests.smoke_demo_audio` with a Tk-enabled Python. This keeps the Mac awake between scores until the check finishes. It plays each score to its ending (64 beats for repeating patterns) and measures missing frames, phase discontinuities and late sends. Pass a score filename to check one piece. Add `--exercise-grid` to alternate zoom and Fit and move the pane divider throughout playback.

Release verification covers local Apple Silicon use. Windows, Intel Mac execution, other audio devices and sample-level real-time accuracy remain unverified.

## External OSC output

Choose **Playback → External OSC Output…**, select **On**, and enter the listening computer’s IPv4 address or hostname and UDP port. The default destination is localhost port 57120 (SuperCollider language). Press Play. Enable **Silent playback** to use only the external instrument. Editing an active output pauses playback and clears pending external notes. The app remembers your destination and routes locally. Sending starts off when you reopen boustro.

Each event row has a send checkbox, a literal OSC address, and a space-separated argument list. Reorder or omit fields to match your receiver. For example, set the Note address to `/bass/hit` and its arguments to `pitch param:amp hold` to send three numbers. A missing named control sends zero. The `controls` field expands to all name/value pairs. Focus a row to see its available fields. **Restore standard routes** restores the mappings shown below.

Each datagram is a plain OSC message sent at its scheduled musical time. Local scheduling and network latency affect arrival time. Ratchets and chords produce individual note messages. In the standard mapping, numeric controls follow the note arguments as alternating names and values.

| Address | Arguments in order |
| --- | --- |
| `/boustro/note` | Playhead ID, instrument name, mapped pitch (Hz for pitched instruments, binding value for raw/variant instruments), hold in seconds, score beat, then control pairs |
| `/boustro/control` | Playhead ID, instrument name, control name, value |
| `/boustro/ramp` | Playhead ID, instrument name, control name, initial value, target value, duration in seconds |
| `/boustro/part/stop` | Playhead ID leaving a section |
| `/boustro/stop` | No arguments. Silence voices on pause, panic or output disconnect. |

In SuperCollider, evaluate the following to inspect notes. Set boustro’s destination port to the number printed by the first line.

```supercollider
NetAddr.langPort.postln;
OSCdef(\boustroNotes, { |msg| msg.postln }, '/boustro/note');
```

In vanilla Pd, connect `[netreceive -u -b 9000]` → `[oscparse]` → `[list trim]` → `[route boustro]` → `[route note control ramp part stop]`. Set boustro’s destination port to 9000. The first outlet delivers the note arguments in the order above.

## Composition tools

Browse **File → Examples** by topic for ten [four-bar studies](LANGUAGE.md#composition-tools), one for each feature.

Open **File → Examples → Arrangement and composition → Glass Relay** for a 32-beat study in sliced audio, shared swing, patterns, modulation, Roman chords, onset responses, routed melodies, evolving sections, functions and weighted choice. Start at the beginning to capture the tape. See the [composition tools reference](LANGUAGE.md#composition-tools) for individual examples.
