# Galdr for boustro and SuperCollider

Open **Instruments → Browse and Audition…**, search for **Galdr**, double-click a voice, and choose **Add to project**. The bank contains the editable Init voice (`galdr`) and 26 named factory sounds. Each compiled definition has its own defaults and accepts MIDI-pitched notes in boustro.

```text
note(36, instrument: \galdrTundraBass, step: 1/2, hold: 1/3, cutoff: 820)
note([48, 55, 63], instrument: \galdrFrozenChoir, step: 8, hold: 7, vowel: 0.52)
note(72, instrument: \galdrIronBell, step: 2, hold: 1, fmAmt: 0.68)
```

| Control | Musical use |
| --- | --- |
| `osc1Wave`, `osc2Wave` | Choose saw, square, pulse, triangle, sine or wavetable with values 0–5. |
| `osc1Uni`, `osc1Det`, `osc1Spread` | Set 1–7 oscillators, their detuning in cents and stereo spread from 0–1. The second oscillator has the same controls. |
| `osc1Morph`, `osc2Morph` | Sweep through the 32 wavetable frames from sine to the metallic spectrum. |
| `fmAmt`, `oscSync` | Set oscillator 2’s modulation of oscillator 1, or hard-sync oscillator 1 to oscillator 2. |
| `filterType`, `cutoff`, `resonance` | Choose LP24, LP12, HP, BP or formant with values 0–4. Set frequency in Hz. In formant mode, 1000 Hz gives the original formant positions. |
| `vowel`, `wheel`, `pressure`, `velocity` | Values from 0–1. Sweep the five vowel positions or control the factory patch’s expression routings. |
| `modSrc1` … `modSrc8`, `modDst1` … `modDst8`, `modAmt1` … `modAmt8` | Route the two LFOs, envelopes, expression and per-note randomness. The source and destination numbering follows Galdr. For example, source 2, destination 5 and amount 0.35 move oscillator 1's wavetable with LFO 2. |
| `bzLvl`, `bzDensity`, `bzSize`, `bzPitch`, `bzSpread` | Add stereo grains of resonant noise. Density is grains per second, size is seconds and pitch is Hz. |
| `distType`, `distDrive`, `crushBits`, `rmMix`, `tremDepth` | Choose soft, hard, fold or grim distortion with values 0–3. Use the crusher, ring modulator and tremolo for rhythmic or metallic sounds. |
| `delaySync`, `lfo1Sync`, `lfo2Sync`, `tremSync` | Zero selects the free rate. Values 1–9 select eight beats down to an eighth of a beat, including triplet divisions. boustro supplies the project BPM. |
| `revMix`, `revSize`, `revDamp`, `revShimmer` | Blend the eight-line cavern reverb, change its decay and damping, and feed an octave up into the tank. |

## How the port plays

One SynthDef instance plays one gated note. boustro supplies chords, arpeggio notes and tuning. The three arp patches have timed example phrases in the browser. Standalone SuperCollider can retune a held node with `freq` and `glide`. Use `bend` in semitones and `pressure` for note expression.

The native UGens implement Galdr’s PolyBLEP oscillators, unison, hard sync, oscillator FM, mipmapped wavetables and Blizzard grains. The SynthDef implements the filters, three envelopes, eight modulation slots and effects. Each note has its own LFOs, Blizzard envelope, distortion and chorus. The nonlinear stages run at server rate. Chorus and octave shimmer use SuperCollider delay and pitch-shift units.

The echo and cavern reverb are shared, as in Galdr. boustro starts one room for each part and instrument that needs it, after the part’s voices and before its gain and sends. Each note brings its own `delayMix` and `revMix` amounts. The other echo and reverb settings belong to the room, so the latest note’s values apply to the whole part. A voice ends with its release and the room carries the tail. Fading a held note with `ramp(\amp, to: 0)` silences the note, and the echo and reverb already in the room die away after it. To silence the room as well, fade the part with `gain(-90, beats: 1/8)`. With `delayMix: 0` and `revMix: 0` a part starts no room. A project that carries an older compiled copy of a voice keeps a separate reverb for each note.

## Standalone SuperCollider

The Apple Silicon boustro app includes the server plugin. For a separate Apple Silicon SuperCollider 3.14 server, put `Galdr.scx` and `Galdr.sc` in a Galdr folder under `Platform.userExtensionDir`, recompile the class library and restart the server. Use `s.options.memSize = 65536` and `s.options.numWireBufs = 256` before booting for polyphonic patches. Load the compiled bank with `s.sendMsg(\d_loadDir, "/absolute/path/to/galdr")`, then run the following after the definitions finish loading.

```supercollider
x = Synth(\galdrFrozenChoir, [\freq, 220, \amp, 0.12, \vowel, 0.4]);
x.set(\vowel, 0.75);
x.set(\gate, 0);
```

Played this way a voice is dry. To add the echo and reverb, load `boustro/dsp/boustroGaldrRoom.scsyndef`, start that synth after the voices, and give both the same private audio buses as `boustroEchoBus` (stereo) and `boustroRoomBus` (mono).

Evaluate `voices.scd` in place to regenerate the definitions. It reads `presets.scd` and the shared boustro gain-ramp function in `../../ramp_level.scd`. The repository includes the language classes in `examples/synthdefs/collections/classes/Galdr.sc`, the arm64 server plugin in `packaging/macos/voice-plugins/Galdr.scx` and the native sources in this bank’s `native` directory. The repository’s `scripts/build_voice_plugins.py` builds the plugin using the SuperCollider headers.

Galdr is copyright © 2026 Andrea De Murtas. The adapted DSP, presets and SuperCollider port are distributed under GPL-3.0-or-later. [Upstream revision dd24d98](https://github.com/andreademurtas/galdr/tree/dd24d989a52acfbf53bfd55cca90e4590eebe29c) · [License](LICENSE)
