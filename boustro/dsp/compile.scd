(
var dir = thisProcess.nowExecutingPath.dirname;
SynthDef(\boustroControlLine, { |bus, initial, target, seconds|
    ReplaceOut.kr(bus, Line.kr(initial, target, seconds));
}).writeDefFile(dir);
SynthDef(\boustroAudioLine, { |bus, initial, target, seconds|
    ReplaceOut.ar(bus, Line.ar(initial, target, seconds));
}).writeDefFile(dir);
SynthDef(\boustroTimingInfo, {
    SendReply.kr(Impulse.kr(0), '/boustro/timing', [BlockSize.ir, NumControlBuses.ir, SampleRate.ir,
        NumAudioBuses.ir, NumInputBuses.ir + NumOutputBuses.ir]);
    Line.kr(0, 1, 0.01, doneAction: 2);
}).writeDefFile(dir);
// Isolate this group on the main stereo output, including hard-wired Out(0) voices.
SynthDef(\boustroPartInput, { |scratch|
    ReplaceOut.ar(scratch, In.ar(0, 2));
    ReplaceOut.ar(0, [DC.ar(0), DC.ar(0)]);
}).writeDefFile(dir);
SynthDef(\boustroPartOutput, { |scratch, initial, target, seconds|
    var db = Line.ar(initial, target, seconds);
    ReplaceOut.ar(0, In.ar(scratch, 2) + (In.ar(0, 2) * db.dbamp));
}).writeDefFile(dir);
SynthDef(\boustroSend, { |scratch, bus, initial, target, seconds|
    var part = In.ar(0, 2) - In.ar(scratch, 2);
    Out.ar(bus, part * Line.ar(initial, target, seconds));
}).writeDefFile(dir);
0.exit;
)
