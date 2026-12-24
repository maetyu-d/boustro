(
// Only used on the isolated shared-server test fixture.
var directory=thisProcess.nowExecutingPath.dirname;
SynthDef(\boustroReplayMonitor, {
    var stereo=In.ar(0,2), clock=Impulse.kr(20);
    SendReply.kr(clock, '/boustroMeter', Peak.kr(A2K.kr(stereo),clock));
    Out.ar(4094,stereo);
    ReplaceOut.ar(0,Silent.ar(2));
}).writeDefFile(directory);
SynthDef(\boustroReplayProbe, {
    RecordBuf.ar(InFeedback.ar(4094,2),1,loop:0);
}).writeDefFile(directory);
SynthDef(\boustroReplayDelay, { |srcIn=0, destFX=0|
    var input=In.ar(srcIn,2);
    var time=SampleDur.ir * 4096;
    Out.ar(destFX,(DelayN.ar(input,1,time) * 0.5) + (DelayN.ar(input,1,time * 2) * 0.25));
}).writeDefFile(directory);
0.exit;
)
