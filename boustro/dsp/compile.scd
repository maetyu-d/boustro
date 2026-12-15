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
        NumAudioBuses.ir, NumInputBuses.ir + NumOutputBuses.ir, NumBuffers.ir]);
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
// Snapshot the hardware bus before this client's group. The end-of-group recorder
// subtracts it so other scsynth clients are excluded from a take.
SynthDef(\boustroSampleInput, { |prior|
    ReplaceOut.ar(prior, In.ar(0, 2));
}).writeDefFile(dir);
SynthDef(\boustroSampleClock, { |clockBus|
    OffsetOut.ar(clockBus, DC.ar(1));
    Line.kr(0, 1, 3 * ControlDur.ir, doneAction: 2);
}).writeDefFile(dir);
SynthDef(\boustroSampleRecord, { |buf, first, frames, prior, clockBus|
    var onset, index, active, mix;
    onset = In.ar(clockBus);
    index = Phasor.ar(onset, 1, 0, 16777215) - 1;
    active = (PulseCount.ar(onset) > 0) * (index < frames);
    mix = In.ar(0, 2) - In.ar(prior, 2);
    // Frame zero is a sink for inactive frames on either block edge.
    BufWr.ar(mix, buf, (first + index) * active, loop: 0);
    Line.kr(0, 1, (frames + (3 * BlockSize.ir)) * SampleDur.ir, doneAction: 2);
}).writeDefFile(dir);
SynthDef(\boustroSampleReplay, { |buf, first, frames, playFrames, reverse=0|
    var step = frames / playFrames;
    var phase = Phasor.ar(0, step, 0, frames + (BlockSize.ir * step * 4) + 1);
    var signal = BufRd.ar(2, buf, first + Select.ar(reverse, [phase, frames - 1 - phase]).clip(0, frames - 1), 0, 2);
    OffsetOut.ar(0, signal * (phase < frames));
    Line.kr(0, 1, (playFrames + (3 * BlockSize.ir)) * SampleDur.ir, doneAction: 2);
}).writeDefFile(dir);
0.exit;
)
