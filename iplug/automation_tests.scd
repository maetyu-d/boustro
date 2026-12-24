(
// Use the same voice and envelope for both imported automation rates.
var dir = thisProcess.nowExecutingPath.dirname.dirname +/+ "build/automation-tests";
[\ar, \kr].do { |rate|
    SynthDef(\boustroTone, { |out=0, freq=440, gate=1|
        var amp = if(rate == \ar, { \amp.ar(0.12) }, { \amp.kr(0.12) });
        var env = EnvGen.ar(Env.asr(0.005, 1, 0.08), gate, doneAction: 2);
        OffsetOut.ar(out, (SinOsc.ar(freq) * env * amp) ! 2)
    }).writeDefFile(dir +/+ rate.asString);
};
0.exit;
)
