// A note-gated instrument for the GutterSynth UGen. Pitch moves both modal banks.
(
var gain = (thisProcess.nowExecutingPath.dirname +/+ "../../ramp_level.scd").load;
var holdGate = (thisProcess.nowExecutingPath.dirname +/+ "../../hold_gate.scd").load;
SynthDef(\gutterSynth, { |out=0, freq=220, gate=1, amp=0.1, pan=0,
    gamma=0.8, omega=0.06, damping=0.13, dt=0.32, smoothing=0.8,
    drive=1.4, resonance=24, spread=0.025, attack=0.012, release=0.22|
    var ratios = [1, 1.27, 1.51, 1.9, 2.32, 2.8, 3.14, 3.96, 4.76, 5.9, 7.2, 8.83];
    var base = freq.clip(20, 12000).lag(0.035) / pi;
    var offset = spread.clip(0, 0.15).lag(0.06);
    var ceiling = SampleRate.ir * 0.13;
    var first = (base * ratios).clip(5, ceiling);
    var second = (base * ratios * (1 + offset)).clip(5, ceiling);
    var qs = resonance.clip(10, 150).lag(0.06) ! ratios.size;
    var signal = GutterSynth.ar(
        gamma: gamma.clip(0.01, 8), omega: omega.clip(0.0001, 1),
        // The native unit advances forcing time once per output sample.
        c: damping.clip(0.001, 1), dt: dt.clip(0.001, 4) * (48000 / SampleRate.ir),
        singlegain: drive.clip(0.05, 4), smoothing: smoothing.clip(0, 5),
        togglefilters: 1, distortionmethod: 1, oversampling: 1,
        enableaudioinput: 0, audioinput: DC.ar(0),
        gains1: 1, gains2: 0.75, freqs1: `first, qs1: `qs, freqs2: `second, qs2: `qs
    );
    var key = holdGate.(gate);
    var env = Env.asr(attack.max(0.002), 1, release.max(0.005)).ar(doneAction: 2, gate: key);
    OffsetOut.ar(out, Pan2.ar((LeakDC.ar(signal) * 7).tanh * env, pan) * gain.(amp, key));
}).writeDefFile(thisProcess.nowExecutingPath.dirname);
)
