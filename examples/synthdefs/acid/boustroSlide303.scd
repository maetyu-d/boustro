// boustro voice inspired by Chris Kiefer's 303 emulation. boustro supplies the clock.
// A persistent node keeps its pitch history across steps. t_hit retriggers the filter.
SynthDef("boustroSlide303", { |out=0, freq=55, gate=1, t_hit=1,
    accent=0, slide=0.06, cutoff=420, sweep=2500, decay=0.16, rq=0.22, shape=0.25, pan=0,
    boustroTo_cutoff=420, boustroTime_cutoff=0, t_boustroRamp_cutoff=0|
    var amp = \amp.ar(0.1);
    var pitch = LagUD.kr(freq, slide, slide * 0.48).clip(20, 12000);
    var env = Decay2.kr(t_hit, 0.003, decay);
    var memory = LagUD.kr(accent, 0.018, 0.19);
    var vco = XFade2.ar(Saw.ar(pitch * LFNoise1.kr(0.4).range(0.998, 1.002)), Pulse.ar(pitch, 0.48), shape * 2 - 1);
    var phase = Sweep.ar(T2A.ar(t_boustroRamp_cutoff), (boustroTime_cutoff > 0) / boustroTime_cutoff.max(SampleDur.ir)).clip(0, 1);
    var base = Select.ar(boustroTime_cutoff.abs > 0,
        [K2A.ar(cutoff), cutoff + ((boustroTo_cutoff - cutoff) * phase)]);
    var filter = RLPF.ar(vco, (base + (env * sweep * (1 + memory))).clip(30, 16000), rq);
    var level = EnvGen.kr(Env.asr(0.004, 1, 0.06), gate, doneAction: 2);
    OffsetOut.ar(out, Pan2.ar(LeakDC.ar((filter * 1.8).tanh), pan, level * (0.3 + env * (0.7 + accent * 0.2))) * amp);
}).writeDefFile(thisProcess.nowExecutingPath.dirname);
