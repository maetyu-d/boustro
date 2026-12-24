(
var directory=thisProcess.nowExecutingPath.dirname;
// Measure only the contribution of the retiring group on a shared output.
SynthDef(\boustroTailBefore, { |scratch=2|
    ReplaceOut.ar(scratch, In.ar(0, 2));
}).writeDefFile(directory);
[\boustroTailAfter, \boustroTailSingle].do { |name, i|
    SynthDef(name, { |scratch=2|
        var delta=In.ar(0,2)-In.ar(scratch,2);
        var clock=Impulse.kr(20);
        var input=if(i==1,{ A2K.kr(delta) },{ delta });
        SendReply.kr(clock, '/boustroTail', Peak.kr(input,clock));
    }).writeDefFile(directory);
};
0.exit;
)
