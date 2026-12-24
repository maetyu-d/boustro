(
var directory=thisProcess.nowExecutingPath.dirname;
[\boustroTestMonitor, \boustroTestMonitorSingle].do { |name, i|
SynthDef(name, {
    var stereo=In.ar(0,2);
    var clock=Impulse.kr(20);
    // At block size one, A2K retains every sample and avoids Peak_next_ak_k.
    var input=if(i==1,{ A2K.kr(stereo) },{ stereo });
    SendReply.kr(clock, '/boustroMeter', Peak.kr(input,clock));
    ReplaceOut.ar(0, Silent.ar(2));
}).writeDefFile(directory);
};
0.exit;
)
