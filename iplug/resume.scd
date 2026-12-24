(
var directory=thisProcess.nowExecutingPath.dirname;
SynthDef(\boustroSampleResume, { |buf, first, frames, playFrames, reverse=0, elapsed=0|
    var step = frames / playFrames;
    var index = Phasor.ar(0, 1, elapsed, playFrames + (BlockSize.ir * 4) + 1);
    var phase = index * step;
    var signal = BufRd.ar(2, buf, first + Select.ar(reverse, [phase, frames - 1 - phase]).clip(0, frames - 1), 0, 2);
    OffsetOut.ar(0, signal * (index >= 0) * (index < playFrames));
    Line.kr(0, 1, (playFrames - elapsed + (3 * BlockSize.ir)) * SampleDur.ir, doneAction: 2);
}).writeDefFile(directory);
SynthDef(\boustroBusReplay, { |inBus, buf, first, frames, playFrames, reverse=0, waitFrames=0|
    var step = frames / playFrames;
    var index = Phasor.ar(0, 1, 0, waitFrames + playFrames + (BlockSize.ir * 4) + 1) - waitFrames;
    var phase = index * step;
    var signal = BufRd.ar(2, buf, first + Select.ar(reverse, [phase, frames - 1 - phase]).clip(0, frames - 1), 0, 2);
    OffsetOut.ar(inBus, signal * (index >= 0) * (index < playFrames));
    Line.kr(0, 1, (waitFrames + playFrames + (3 * BlockSize.ir)) * SampleDur.ir, doneAction: 2);
}).writeDefFile(directory);
SynthDef(\boustroBusMix, { |inBus|
    Out.ar(0, In.ar(inBus, 2));
}).writeDefFile(directory);
0.exit;
)
