SynthDef(\boustroPlaybackPilot, {
    ReplaceOut.ar(1, SinOsc.ar(997) * 0.25)
}).writeDefFile(thisProcess.nowExecutingPath.dirname);
0.exit;
