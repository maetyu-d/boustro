// A rectangular pulse exposes gate edges directly in the rendered PCM.
(
var holdGate = (thisProcess.nowExecutingPath.dirname +/+ "../../examples/synthdefs/hold_gate.scd").load;
SynthDef(\boustroTimingProbe, { |out=0, freq=440, gate=1|
    var key = holdGate.(gate);
    OffsetOut.ar(out, (key * 0.25) ! 2);
}).writeDefFile(thisProcess.nowExecutingPath.dirname);
0.exit;
)
