// Records the internal test bus on a private scsynth. No hardware output.
SynthDef(\boustroTimingCapture, { |buf=0, bus=16|
    RecordBuf.ar(In.ar(bus, 1), buf, loop: 0, doneAction: 2);
}).writeDefFile(thisProcess.nowExecutingPath.dirname);
0.exit;
