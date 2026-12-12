# GutterSynth

Search for **GutterSynth** in **Instruments → Browse and Audition…**, then choose **Add to project**. boustro’s Apple Silicon app includes the native UGen and both compiled voices. An external scsynth server needs a compatible GutterSynth plugin.

## Strikes and friction with gutterBody

The browser phrase plays a soft strike, a harder strike, a sustained rub and a breathy pitched note. Enter a single MIDI note to audition the default strike.

A short contact can set a body ringing long after the exciter has stopped. In `gutterBody`, the audio input to GutterSynth supplies that contact. The output comes from the model’s two resonator banks. MIDI pitch moves the first bank across eight irregularly spaced modes. The second follows a quarter of that interval and supplies a more stable body colour.

Try these at the same pitch and hold. The first dies away during the hold. The second continues to rub until you release it.

```text
note(62, instrument: \gutterBody, hold: 2, contact: 0, hardness: 0.75)
note(62, instrument: \gutterBody, hold: 2, contact: 1, hardness: 0.35)
```

`contact` blends a single impact with sustained friction. `hardness` sets the excitation bandwidth and impact duration. `gamma` sets the force, `damping` acts on the oscillator, `resonance` sets filter Q, and `spread` raises the body bank by up to 15%. [SuperCollider port and help](https://github.com/madskjeldgaard/guttersynth-sc) · [boustro contact SynthDef](body.scd)

For a breathy attack that settles into a pitched note, try `note(75, instrument: \gutterBody, hold: 2, contact: 0.58, focus: 0.72)`. The `focus` control blends filtered noise with a short feedback delay tuned to the note. That blend builds over the first 95 ms of contact. Set it to zero for diffuse friction, or raise it toward one to bring out the pitch during the sustain.

## Continuous forcing with gutterSynth

The oscillator excites two banks of twelve resonances. MIDI pitch transposes the resonances together. The oscillator has its own rate, so changing the note can bring different harmonics forward. boustro calibrates the internal forcing against 48 kHz so the same `omega` and `dt` give the same forcing frequency at 44.1, 48 and 96 kHz. boustro uses internal excitation and 2× oversampling.

| Controls | What they change |
| --- | --- |
| `gamma`, `omega`, `dt` | Strength and angular rate of the forcing signal, and the oscillator’s time step |
| `damping`, `smoothing`, `drive` | Oscillator damping, smoothing and feedback gain |
| `resonance`, `spread` | Filter Q and proportional detuning of the second bank |
| `attack`, `release`, `amp`, `pan` | Envelope times in seconds, output level and stereo placement |

```text
note(55, instrument: \gutterSynth, step: 2, hold: 3/2, gamma: 1.2, spread: 0.06)
```

Tom Mudd designed Gutter Synth. Scott Carver and Mads Kjeldgaard ported it to C++ and SuperCollider. The included plugin is based on revision `fb481d47336cdf45c1c19ca8392d982657a8c136`. boustro’s small native edits check the filter-bank size, read scalar excitation at its declared rate and keep Q separately for each filter in each bank. The boustro SynthDef adds note gating, stereo positioning and smoothed modal tuning. [Upstream repository](https://github.com/madskjeldgaard/guttersynth-sc/tree/fb481d47336cdf45c1c19ca8392d982657a8c136) · [GPL license](LICENSE) · [boustro SynthDef](voice.scd)

The native source ships under `native/` and the SuperCollider class is in the parent collection’s `classes/` directory. The collection rebuild commands compile both the server plugin and the SynthDef. [Build instructions](../README.md#sources-and-rebuilding)
