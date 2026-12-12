// An ordinary imported control and a short release tail expose each ramp sample.
(
[\boustroPlainLevel, \boustroPlainAudio].do { |name, index|
    SynthDef(name, { |out=0, freq=440, gate=1|
        var level = if(index == 0, { DC.ar(1) * \level.kr(0) }, { \level.ar(0) });
        var active = (gate > 0) + Trig1.kr(HPZ1.kr(gate).neg, 0.002);
        FreeSelf.kr(active <= 0);
        OffsetOut.ar(out, (level * active.clip(0, 1)) ! 2);
    }).writeDefFile(thisProcess.nowExecutingPath.dirname);
};
0.exit;
)
