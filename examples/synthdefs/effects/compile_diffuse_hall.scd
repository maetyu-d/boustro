(
SynthDef(\boustroDiffuseHall, { |inBus=0, outBus=0, midDecay=3.8, bassDecay=4.6, trebleRatio=0.32,
    lowFreq=240, hiFreq=3300, early=0.28, late=0.78, width=0.76, rate=0.19, depth=0.22, predelay=0.028|
    var input = DelayC.ar(In.ar(inBus, 2), 0.2, predelay.lag(0.04));
    var wet = NHHall.ar(input, midDecay, width, lowFreq, bassDecay / midDecay.max(0.1),
        hiFreq, trebleRatio, early, late, rate, depth);
    Out.ar(outBus, wet);
}).writeDefFile(thisProcess.nowExecutingPath.dirname);
0.exit;
)
