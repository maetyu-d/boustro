// Contact excitation for the same native Duffing model. Only the resonator output is heard.
(
var gain = (thisProcess.nowExecutingPath.dirname +/+ "../../ramp_level.scd").load;
var holdGate = (thisProcess.nowExecutingPath.dirname +/+ "../../hold_gate.scd").load;
SynthDef(\gutterBody, { |out=0, freq=220, gate=1, amp=0.12, pan=0, contact=0,
    gamma=1.3, hardness=0.55, damping=0.32, resonance=48, spread=0.022,
    attack=0.003, release=0.35, focus=0|
    var pitch = freq.clip(30, 6500).lag(0.035);
    var force = gamma.clip(0.05, 5).lag(0.04);
    var bow = contact.clip(0, 1);
    var edge = hardness.clip(0, 1);
    var grit = LPF.ar(WhiteNoise.ar, (900 + (edge * 10000)).min(SampleRate.ir * 0.4));
    var impact = EnvGen.ar(Env.perc(0.001, 0.008 + ((1-edge) * 0.04), 1, -5));
    // Let sustained contact gather into a pitched resonance after its airy onset.
    // Delay and decay both follow pitch, keeping the same feedback per cycle.
    var period = pitch.reciprocal;
    var focused = CombL.ar(LPF.ar(grit, (pitch * (3 + (edge * 5))).clip(400, 14000)),
        0.04, period, period * 80) * 0.4;
    var mix = focus.clip(0, 1).lag(0.04) * Line.kr(0, 1, 0.095);
    var friction = (grit + (mix * (focused - grit))) * (0.5 + LFNoise2.kr(8).range(-0.24, 0.24));
    var exciter = (impact * (grit + 0.7) * (1 - bow)) + (friction * bow);
    var q = resonance.clip(14, 130).lag(0.04);
    var ratios = [1, 1.48, 2.07, 2.91, 4.15, 5.43, 7.08, 9.36];
    var body = [148, 217, 353, 541, 788, 1143, 1589, 2361];
    // The port's tangent approximation takes normalized frequency and includes pi internally.
    var tuned = ((pitch * ratios).clip(25, SampleRate.ir * 0.32) / pi);
    var shell = ((body * (1 + spread.clip(0, 0.15)) * (pitch / 220).pow(0.25)) / pi);
    var signal = GutterSynth.ar(gamma: force, omega: 0.02, c: damping.clip(0.08, 0.9),
        dt: 0.35, singlegain: 0.5, smoothing: 1.4, togglefilters: 1,
        distortionmethod: 0, oversampling: 0, enableaudioinput: 1, audioinput: exciter,
        gains1: 1, gains2: 0.32, freqs1: `tuned, qs1: `(q ! ratios.size),
        freqs2: `shell, qs2: `((q * 0.7) ! body.size));
    var key = holdGate.(gate);
    var env = Env.asr(attack.max(0.001), 1, release.max(0.01)).ar(doneAction: 2, gate: key);
    OffsetOut.ar(out, Pan2.ar((LeakDC.ar(signal) * (152 - (80 * bow)) * env * gain.(amp, key)).clip2(0.95), pan, 0.7));
}).writeDefFile(thisProcess.nowExecutingPath.dirname);
)
