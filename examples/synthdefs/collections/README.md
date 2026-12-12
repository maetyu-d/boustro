# boustro instrument collection sources

GutterSynth and Galdr ship with boustro alongside the Acid bank. The dxkDrums, SynthDEFaults and PortedPlugins sources and compiled voices are archived here for older projects. Open a compiled file with **Instruments → Import SynthDefs…** to audition or add an archived voice.

| Bank | Contents | Score controls |
| --- | --- | --- |
| dxkDrums | All 15 of Derek Kwan’s kick, snare, hat, clap, cymbal, cowbell and gong definitions. | The primary value is MIDI for a `freq` input, hertz for `basefreq` and the filter frequency for the remaining drums. The controls are listed in the compiled files. |
| SynthDEFaults | 47 entries from Zé Craum’s collection. Names start with `sd` so the originals can coexist with the SCLOrk arrangements. boustro retains the earlier removal of snare909. | Pitched `freq` instruments take MIDI. The violin accepts its native MIDI number. Unpitched drums use filter frequency or pan. |
| PortedPlugins | 15 boustro SynthDefs built from Mads Kjeldgaard’s native synthesis units. | All 15 take MIDI pitch. Try `ppString` with brightness and damping, `ppSync` with ratio and width, or `ppSnareDrum` with snappy and accent. |
| GutterSynth | Two articulations of the native Duffing model. | Use `gutterBody` for impacts and friction. Use `gutterSynth` for continuous sine forcing. [Controls, source and build notes](gutter/README.md) |
| Galdr | Init and 26 factory patches with native Galdr oscillators and Blizzard grains. | MIDI pitch, note gate and project tempo. [Controls and build notes](galdr/README.md) |

## Musical adaptations

The dxk sources include fixes for the fourth snare’s parameter declaration, the hat envelopes and filter controls, and stereo output and gain on layered instruments. The prayer bell frees its node after decaying and responds to amplitude. The waveguide flute accepts short note holds. boustro sets instrument-specific gains when building the bindings.

Three SynthDEFaults entries originally expected a sample buffer or audio bus. **sdSamplerPlayBuf** comes with a short embedded mallet sample. Its primary value transposes in semitones. On a server with a mono buffer already loaded, set `externalBuffer: 1` and `buf` to the buffer number. **sdChoruscompresseffect** processes a detuned saw pair and **sdReverb** processes a sine strike. Both are playable from a note cell and mix their output into the score.

The PortedPlugins voices comprise two analog drums, a plucked string, a struck resonator, drawbars, additive harmonics, pulse, variable saw, hard sync three formant oscillators and three tape-processing voices. The tape voices adapt the AnalogChew, AnalogDegrade and AnalogLoss buffer examples. They default to an embedded waveform and accept a preloaded buffer via `externalBuffer: 1` and `bufnum`. The `mix` control blends dry and processed audio. Each has stereo placement, gain and a finite note lifetime. boustro ships Apple Silicon builds of the 15 required UGens plus MdaUGens and DistortionUGens for the piano and reed organ. A separate SuperCollider server used over OSC must have those UGens installed.

## Sources and rebuilding

- Derek Kwan’s original drum definitions and GPL license. [dxkDrums](https://github.com/derekxkwan/dxkSynthDefs/blob/fb9521b6a9658126bbf41fe464c3c57c8aa38e45/dxkDrums.scd)
- SynthDEFaults, organised by Zé Craum. The edited file retains the individual contributors’ credits. [SynthDEFaults](https://sccode.org/1-5aD)
- PortedPlugins v0.4.1 and its pinned DaisySP dependency. [PortedPlugins](https://github.com/madskjeldgaard/portedplugins/tree/a150a6340949f884739f18db8d4cd61158ee8d12) · [DaisySP](https://github.com/electro-smith/DaisySP/tree/6ad2e5928b1b0af924ae7e6cd23d08967acb8864)
- Paul Kellett and Dan Stowell’s MdaPiano, plus the sc3 Disintegrator UGen. [sc3-plugins](https://github.com/supercollider/sc3-plugins/tree/800db95593579590f6121446b2221ef55a14173c)

The native sources, matching SuperCollider headers and build script are included in [plugin-sources.zip](plugin-sources.zip). Extract them and run the repository’s `scripts/build_voice_plugins.py` with the extracted `supercollider`, `portedplugins` and `sc3-plugins` directories, in that order. Rebuild boustro with `python3 scripts/build_macos.py`.

To regenerate the compiled SynthDefs, put the absolute path to this directory’s `classes` folder in a SuperCollider language configuration file’s `includePaths` list. Run `sclang -D -l path/to/config.yaml examples/synthdefs/collections/compile.scd` from the repository root. This rebuilds the two included collections alongside their sources. To rebuild an archived collection, evaluate its own source file with the same language configuration.
