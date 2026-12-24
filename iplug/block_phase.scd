(
var dir=thisProcess.nowExecutingPath.dirname;
SynthDef(\boustroPhaseClock, { |bus|
    OffsetOut.ar(bus, Phasor.ar(0, 1, 0, 65536));
    Line.kr(0,1,4 * ControlDur.ir,doneAction:2);
}).writeDefFile(dir);
SynthDef(\boustroPhaseRead, { |bus, scoreFrame, t_probe=0|
    var first = A2K.kr(In.ar(bus));
    var elapsed = Phasor.kr(0, BlockSize.ir, 0, 65536);
    ReplaceOut.ar(bus + 1, DC.ar(1) * elapsed);
    // Read the previous block's timestamped ramp at the next block start.
    SendReply.kr(Delay1.kr(t_probe), '/boustroPhase', (elapsed - first - scoreFrame).mod(65536));
}).writeDefFile(dir);
// Both target groups are owned by the app. They run after this clock group.
SynthDef(\boustroPhaseGate, { |bus, outgoing, incoming, timing, begin, finish|
    var frame = (A2K.kr(In.ar(bus + 1)) + BlockSize.ir).mod(65536);
    var go = SetResetFF.kr((frame - begin).abs < 0.5);
    var done = SetResetFF.kr((frame - finish).abs < 0.5);
    Pause.kr(go, timing);
    Pause.kr(go, incoming);
    Pause.kr(1 - done, outgoing);
}).writeDefFile(dir);
// A passive session marker, independent of transport and audio buses.
SynthDef(\boustroPhaseOwner, { |token|
    FreeSelf.kr(token < 0);
}).writeDefFile(dir);
0.exit;
)
