// boustro playable instruments using PortedPlugins v0.4.1.
SynthDef(\ppBassDrum, { |out=0, freq=220, amp=0.1, pan=0, accent=0.65, tone=0.5, decay=0.48|
    var sound = AnalogBassDrum.ar(Impulse.kr(0), 0, accent, freq, tone, decay, 0.5, 0.25);
    var env = Env.linen(0.001, 1.4, 0.06).kr(doneAction: 2);
    Out.ar(out, Pan2.ar(LeakDC.ar(sound) * env, pan, amp));
}).writeDefFile(thisProcess.nowExecutingPath.dirname);

SynthDef(\ppSnareDrum, { |out=0, freq=220, amp=0.1, pan=0, accent=0.65, tone=0.5, decay=0.45, snappy=0.65|
    var sound = AnalogSnareDrum.ar(Impulse.kr(0), 0, accent, freq, tone, decay, snappy);
    var env = Env.linen(0.001, 1.4, 0.06).kr(doneAction: 2);
    Out.ar(out, Pan2.ar(LeakDC.ar(sound) * env, pan, amp));
}).writeDefFile(thisProcess.nowExecutingPath.dirname);

SynthDef(\ppString, { |out=0, freq=220, amp=0.1, pan=0, structure=0.42, brightness=0.7, damping=0.45|
    var sound = StringVoice.ar(Impulse.kr(0), 0, freq, 0.8, structure, brightness, damping);
    var env = Env.linen(0.001, 2.4, 0.06).kr(doneAction: 2);
    Out.ar(out, Pan2.ar(LeakDC.ar(sound) * env, pan, amp));
}).writeDefFile(thisProcess.nowExecutingPath.dirname);

SynthDef(\ppResonator, { |out=0, freq=220, amp=0.1, pan=0, structure=0.35, brightness=0.6, damping=0.45|
    var sound = Resonator.ar(PinkNoise.ar * Env.perc(0.001, 0.012).ar, freq, 0.17, 24, structure, brightness, damping);
    var env = Env.linen(0.001, 2.4, 0.06).kr(doneAction: 2);
    Out.ar(out, Pan2.ar(LeakDC.ar(sound) * env, pan, amp));
}).writeDefFile(thisProcess.nowExecutingPath.dirname);

SynthDef(\ppDrawbars, { |out=0, freq=220, amp=0.1, pan=0, gate=1, saw=0.4, square=0.6, upper=0.25|
    var sound = OscBank.ar(freq, 0.7, saw, square, upper, upper, 0.14, 0.12, 0.06);
    var env = Env.asr(0.008, 1, 0.14).kr(doneAction: 2, gate: gate);
    Out.ar(out, Pan2.ar(LeakDC.ar(sound) * env, pan, amp));
}).writeDefFile(thisProcess.nowExecutingPath.dirname);

SynthDef(\ppHarmonics, { |out=0, freq=220, amp=0.1, pan=0, gate=1, slope=1.3|
    var sound = HarmonicOsc.ar(freq, 1, Array.fill(16, { |i| (i + 1).reciprocal.pow(slope.clip(0.5, 4)) * 0.12 }));
    var env = Env.asr(0.008, 1, 0.14).kr(doneAction: 2, gate: gate);
    Out.ar(out, Pan2.ar(LeakDC.ar(sound) * env, pan, amp));
}).writeDefFile(thisProcess.nowExecutingPath.dirname);

SynthDef(\ppPulse, { |out=0, freq=220, amp=0.1, pan=0, gate=1, width=0.4|
    var sound = BLOsc.ar(freq.max(12), width.clip(0.02, 0.98), 2).clip2(1);
    var env = Env.asr(0.008, 1, 0.14).kr(doneAction: 2, gate: gate);
    Out.ar(out, Pan2.ar(LeakDC.ar(sound) * env, pan, amp));
}).writeDefFile(thisProcess.nowExecutingPath.dirname);

SynthDef(\ppVarSaw, { |out=0, freq=220, amp=0.1, pan=0, gate=1, width=0.4, shape=0.45|
    var sound = NeoVarSawOsc.ar(freq, width, shape);
    var env = Env.asr(0.008, 1, 0.14).kr(doneAction: 2, gate: gate);
    Out.ar(out, Pan2.ar(LeakDC.ar(sound) * env, pan, amp));
}).writeDefFile(thisProcess.nowExecutingPath.dirname);

SynthDef(\ppSync, { |out=0, freq=220, amp=0.1, pan=0, gate=1, width=0.45, shape=0.65, ratio=1.5|
    var sound = VarShapeOsc.ar(freq, width, shape, 1, freq * ratio);
    var env = Env.asr(0.008, 1, 0.14).kr(doneAction: 2, gate: gate);
    Out.ar(out, Pan2.ar(LeakDC.ar(sound) * env, pan, amp));
}).writeDefFile(thisProcess.nowExecutingPath.dirname);

SynthDef(\ppFormant, { |out=0, freq=220, amp=0.1, pan=0, gate=1, formant=900, phase=0.5|
    var sound = NeoFormant.ar(formant, freq, phase);
    var env = Env.asr(0.008, 1, 0.14).kr(doneAction: 2, gate: gate);
    Out.ar(out, Pan2.ar(LeakDC.ar(sound) * env, pan, amp));
}).writeDefFile(thisProcess.nowExecutingPath.dirname);

SynthDef(\ppVosim, { |out=0, freq=220, amp=0.1, pan=0, gate=1, formant1=750, formant2=1220, shape=0.2|
    var sound = VosimOsc.ar(freq, formant1, formant2, shape);
    var env = Env.asr(0.008, 1, 0.14).kr(doneAction: 2, gate: gate);
    Out.ar(out, Pan2.ar(LeakDC.ar(sound) * env, pan, amp));
}).writeDefFile(thisProcess.nowExecutingPath.dirname);

SynthDef(\ppZOsc, { |out=0, freq=220, amp=0.1, pan=0, gate=1, formant=750, shape=0.5, mode=0.5|
    var sound = ZOsc.ar(freq, formant, shape, mode);
    var env = Env.asr(0.008, 1, 0.14).kr(doneAction: 2, gate: gate);
    Out.ar(out, Pan2.ar(LeakDC.ar(sound) * env, pan, amp));
}).writeDefFile(thisProcess.nowExecutingPath.dirname);

// Adapted from the three ChowDSP help-file buffer examples in PortedPlugins.
// The default loop is generated in the graph so the private server can play it immediately.
{
var dir = thisProcess.nowExecutingPath.dirname;
var tapeVoice = { |name, process|
    SynthDef(name, { |out=0, freq=220, amp=0.1, gate=1, pan=0, mix=0.85, bufnum=0, externalBuffer=0|
        var loop = LocalBuf.newFrom(Array.fill(256, { |i|
            var phase = i * 2pi / 256;
            (phase.sin + (0.4 * (3 * phase).sin) + (0.18 * (7 * phase).sin)) * 0.6
        }));
        var buf = Select.kr(externalBuffer, [loop, bufnum]);
        var rate = Select.kr(externalBuffer, [freq * 256 / SampleRate.ir, BufRateScale.kr(buf) * freq / 220]);
        var dry = PlayBuf.ar(1, buf, rate, loop: 1);
        var sound = SelectX.ar(mix.clip(0,1), [dry, process.value(dry)]);
        var env = Env.asr(0.008, 1, 0.12).kr(doneAction: 2, gate: gate);
        Out.ar(out, Pan2.ar(LeakDC.ar(sound) * env, pan, amp));
    }).writeDefFile(dir);
};
tapeVoice.value(\ppTapeChew, { |dry|
    AnalogChew.ar(dry, \depth.kr(0.6), \rate.kr(0.5), \variance.kr(0.5))
});
tapeVoice.value(\ppTapeDegrade, { |dry|
    AnalogDegrade.ar(dry, \depth.kr(0.65), \amount.kr(0.55), \variance.kr(0.5), \envelope.kr(0.5))
});
tapeVoice.value(\ppTapeLoss, { |dry|
    AnalogLoss.ar(dry, \gap.kr(0.5), \thickness.kr(0.9), \spacing.kr(0.5), \speed.kr(0.5))
});
}.value;
