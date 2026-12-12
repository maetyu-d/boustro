# SH-101-style instruments

These three original boustro SynthDefs run in the bundled scsynth. In **Instruments → Import SynthDefs…**, open a compiled voice and choose **Add to project**, then assign it to a playhead or select it with a `use` cell. All three take MIDI note numbers. Try each example on its own playhead.

| Voice | Sound | Try in a grid cell |
| --- | --- | --- |
| `sh101Sub` | Monophonic saw, pulse and octave-down square. A strike opens the amplitude gate for the note’s hold and excites a short filter envelope. | `note(36, step:1/2, hold:1)` followed by `note(43, strike:0, glide:0.12, step:1/2)` |
| `sh101PWM` | A triangle LFO moves the pulse width under a sustained note. A shared ADSR shapes amplitude and filter brightness. | `note(67, step:2, hold:2, width:0.35, pwm:0.24, rate:1.5)` |
| `sh101Pluck` | A short envelope narrows the pulse as the filter closes. A little noise gives the attack an edge. | `note(55, step:1/2, hits:3, hold:1/8, noise:0.14, resonance:0.7)` |

The sub bass keeps one synth per lane. A new strike restarts its hold timer. A tied note (`strike:0`) updates pitch during the previous hold. Use `glide` in seconds to set pitch lag. The PWM and pluck voices use ordinary boustro gates and can overlap when their holds exceed their steps. All three expose cutoff in Hz, resonance from 0 to 1, and filter-envelope sweep in octaves.

## Research and design

Roland’s source mixer blends saw, pulse, sub and noise. The hardware offers manual, LFO and envelope control of pulse width. These were the starting points for the bass, moving lead and pluck. boustro uses SuperCollider’s stock four-pole BLowPass4 in each patch. Hardware filter response and self-oscillation have not been matched. [Roland technical specifications](https://support.roland.com/hc/en-us/articles/201921519-SH-101-Technical-Specifications) · [SuperCollider filter documentation](https://doc.sccode.org/Classes/BLowPass4.html)

Two independent studies in the SuperCollider synthesis challenge are useful listening and implementation references. Eric Sluyter combines a saw, an octave-down square and noise, then uses DFM1 to shape the filter response. Thresholdpeople uses a retriggerable envelope on a single synth and explores the interaction between glide and envelope timing. Monome’s Moonshine study provides a simpler example of a pulse/saw/sub/noise mixer feeding an envelope-controlled filter. The boustro graphs and audition phrases were written for this bank. [Eric Sluyter’s patch](https://scsynth.org/t/super-cool-supercollider-synthesis-challenge-prize/3777/2) · [Thresholdpeople’s patch](https://scsynth.org/t/super-cool-supercollider-synthesis-challenge-prize/3777/7) · [Monome engine study](https://monome.org/docs/norns/engine-study-1/)

Recompile all three from the repository root with `sclang -D examples/synthdefs/sh101/compile.scd`.
