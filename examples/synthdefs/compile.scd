(
var directory = thisProcess.nowExecutingPath.dirname;
SynthDef(\boustroTone, { |out=0, freq=440, amp=0.12, gate=1,
    boustroTo_amp=0, boustroTime_amp=0, t_boustroRamp_amp=0|
    var phase = Sweep.ar(T2A.ar(t_boustroRamp_amp), (boustroTime_amp > 0) / boustroTime_amp.max(SampleDur.ir)).clip(0, 1);
    var level = Select.ar(boustroTime_amp.abs > 0, [K2A.ar(amp), amp + ((boustroTo_amp - amp) * phase)]);
    var env = EnvGen.ar(Env.asr(0.005, 1, 0.08), gate, doneAction: 2);
    OffsetOut.ar(out, (SinOsc.ar(freq) * env * level) ! 2)
}).writeDefFile(directory);
0.exit;
)
