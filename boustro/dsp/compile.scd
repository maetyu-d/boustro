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
0.exit;
)
