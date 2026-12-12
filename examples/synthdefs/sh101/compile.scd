// Original boustro voices. Run with sclang -D examples/synthdefs/sh101/compile.scd
(
var folder = thisProcess.nowExecutingPath.dirname;
var filter = { |signal, hz, resonance|
    var rq = resonance.clip(0, 1).linexp(0, 1, 1.3, 0.22);
    BLowPass4.ar(signal, hz.clip(35, SampleRate.ir * 0.43), rq)
};
var output = { |writer, out, signal, level, pan|
    writer.ar(out, Pan2.ar(LeakDC.ar(signal).tanh * level, pan))
};

SynthDef(\boustroSH101Sub, { |out=0, freq=55, amp=0.17, gate=1, t_strike=1,
    length=0.25, glide=0, cutoff=380, resonance=0.35, sweep=2.8, decay=0.17,
    saw=0.55, pulse=0.22, sub=0.8, width=0.41, pan=0|
    var pitch = Lag.kr(freq.clip(15, 16000).cpsmidi, glide).midicps;
    var mixer = (Saw.ar(pitch) * saw) + (Pulse.ar(pitch, width) * pulse)
        + (Pulse.ar(pitch * 0.5) * sub);
    var held = Sweep.kr(t_strike, 1) < Latch.kr(length, t_strike);
    var contour = Decay2.kr(t_strike, 0.003, decay);
    var hz = cutoff * (2 ** (sweep * contour));
    var life = EnvGen.kr(Env.asr(0.002, 1, 0.035), gate, doneAction:2);
    output.(Out, out, filter.(mixer * 0.62, hz, resonance),
        amp * life * LagUD.kr(held, 0.004, 0.045), pan)
}).writeDefFile(folder);

SynthDef(\boustroSH101PWM, { |out=0, freq=330, amp=0.16, gate=1,
    cutoff=1050, resonance=0.28, sweep=1.7, width=0.36, pwm=0.19,
    rate=1.2, sub=0.12, attack=0.025, decay=0.32, sustain=0.66, release=0.18, pan=0|
    var pitch = freq.clip(15, 16000);
    var env = EnvGen.kr(Env.adsr(attack, decay, sustain, release), gate, doneAction:2);
    var pw = (width + (LFTri.kr(rate) * pwm)).clip(0.04, 0.96);
    var mixer = Pulse.ar(pitch, pw) + (Saw.ar(pitch) * 0.15) + (Pulse.ar(pitch * 0.5) * sub);
    var hz = cutoff * ((pitch / 220) ** 0.35) * (2 ** (env * sweep));
    output.(OffsetOut, out, filter.(mixer * 0.68, hz, resonance), amp * env, pan)
}).writeDefFile(folder);

SynthDef(\boustroSH101Pluck, { |out=0, freq=165, amp=0.17, gate=1,
    cutoff=430, resonance=0.66, sweep=3.6, noise=0.09, decay=0.13,
    width=0.23, envPWM=0.19, release=0.07, pan=0|
    var pitch = freq.clip(15, 16000);
    var env = EnvGen.kr(Env.adsr(0.002, decay, 0.08, release), gate, doneAction:2);
    var pw = (width + (env * envPWM)).clip(0.04, 0.96);
    var mixer = (Saw.ar(pitch) * 0.46) + (Pulse.ar(pitch, pw) * 0.48)
        + (WhiteNoise.ar * noise);
    var hz = cutoff * (2 ** (sweep * env));
    output.(OffsetOut, out, filter.(mixer, hz, resonance), amp * env, pan)
}).writeDefFile(folder);
0.exit;
)
