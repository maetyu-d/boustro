(
SynthDef(\monitor, {
    RecordBuf.ar([In.ar(0), In.ar(16)], 0, loop:0);
    ReplaceOut.ar(0, Silent.ar(2));
}).writeDefFile(thisProcess.nowExecutingPath.dirname);
SynthDef(\pilot, {
    OffsetOut.ar(16, Impulse.ar(0));
    Line.kr(0,1,0.1,doneAction:2);
}).writeDefFile(thisProcess.nowExecutingPath.dirname);
0.exit;
)
