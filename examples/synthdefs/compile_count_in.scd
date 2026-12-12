(
var directory = thisProcess.nowExecutingPath.dirname;
SynthDef(\boustroCountIn, { |freq=1100, amp=0.06|
    var pulse = SinOsc.ar(freq) * EnvGen.ar(Env.perc(0.001, 0.035), doneAction: 2);
    OffsetOut.ar(0, (pulse * amp) ! 2);
}).writeDefFile(directory);
0.exit;
)
