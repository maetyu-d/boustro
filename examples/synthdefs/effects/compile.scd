(
SynthDef(\boustroEcho, { |inBus=0, outBus=0, delaySeconds=0.375, decaySeconds=2|
    var wet = CombC.ar(In.ar(inBus, 2), 4, delaySeconds.clip(SampleDur.ir, 4), decaySeconds);
    Out.ar(outBus, wet);
}).writeDefFile(thisProcess.nowExecutingPath.dirname);

SynthDef(\boustroTunedBody, { |inBus=0, outBus=0, note=65, structure=0.32, brightness=0.6, damping=0.62, pan=0, level=1|
    var mono = Mix(In.ar(inBus, 2)) * 0.5;
    var wet = Resonator.ar(mono, note.midicps, 0.18, 24, structure, brightness, damping);
    Out.ar(outBus, Pan2.ar(LeakDC.ar(wet), pan, level));
}).writeDefFile(thisProcess.nowExecutingPath.dirname);

SynthDef(\boustroTapeDamage, { |inBus=0, outBus=0, depth=0.45, rate=0.4, variance=0.4, speed=0.6, pan=0, level=1|
    var mono = Mix(In.ar(inBus, 2)) * 0.5;
    var worn = AnalogChew.ar(mono, depth, rate, variance);
    var wet = AnalogLoss.ar(worn, 0.5, 0.5, 0.5, speed);
    Out.ar(outBus, Pan2.ar(LeakDC.ar(wet), pan, level));
}).writeDefFile(thisProcess.nowExecutingPath.dirname);

SynthDef(\boustroMetalShift, { |inBus=0, outBus=0, hz=37, pan=0, level=1|
    var mono = Mix(In.ar(inBus, 2)) * 0.5;
    Out.ar(outBus, Pan2.ar(FreqShift.ar(mono, hz), pan, level));
}).writeDefFile(thisProcess.nowExecutingPath.dirname);

SynthDef(\boustroSharedRoom, { |inBus=0, outBus=0, room=0.6, damp=0.5, lowcut=130, predelay=0.014|
    var input = DelayC.ar(HPF.ar(In.ar(inBus, 2), lowcut), 0.25, predelay);
    Out.ar(outBus, FreeVerb2.ar(input[0], input[1], 1, room, damp));
}).writeDefFile(thisProcess.nowExecutingPath.dirname);

SynthDef(\boustroDrumCrush, { |inBus=0, outBus=0, threshold=(-22), ratio=5, attack=0.005, release=0.09, makeup=5|
    var input = In.ar(inBus, 2);
    var detector = ((input[0].squared + input[1].squared) * 0.5).sqrt;
    var wet = Compander.ar(input, detector, threshold.dbamp, 1, ratio.reciprocal, attack, release);
    Out.ar(outBus, wet * makeup.dbamp);
}).writeDefFile(thisProcess.nowExecutingPath.dirname);

SynthDef(\boustroBreakSmash, { |inBus=0, outBus=0, crush=16, crunch=9, attack=0.002, release=0.083,
    tone=7000, trim=(-6)|
    var ceiling = (-18).dbamp;
    var driven = In.ar(inBus, 2) * crush.lag(0.01).dbamp;
    var peak = driven[0].abs.max(driven[1].abs);
    // LagUD specifies a 60 dB settling time. Expose ordinary envelope time constants.
    var envelope = LagUD.ar(peak, attack * 6.90776, release * 6.90776);
    var limited = driven * (ceiling / envelope.max(ceiling));
    // Symmetrical soft saturation. At zero dB of crunch this stage passes its input.
    var drive = crunch.lag(0.01).dbamp;
    var saturated = limited * drive / (1 + (limited.abs * ((drive - 1) / ceiling)));
    var wet = LPF.ar(saturated, tone.lag(0.01).min(SampleRate.ir * 0.45));
    Out.ar(outBus, wet * trim.lag(0.01).dbamp);
}).writeDefFile(thisProcess.nowExecutingPath.dirname);

SynthDef(\boustroPitchSpread, { |inBus=0, outBus=0, left=(-7), right=7, dispersion=0, timeDispersion=0.008|
    var input = In.ar(inBus, 2);
    var ratios = ([left, right] / 100).midiratio;
    Out.ar(outBus, PitchShift.ar(input, 0.1, ratios, dispersion, timeDispersion));
}).writeDefFile(thisProcess.nowExecutingPath.dirname);

SynthDef(\boustroLongHall, { |inBus=0, outBus=0, decay=4, damp=0.25, size=1, diffusion=0.7, depth=0.1,
    rate=1.3, low=0.72, mid=1, high=0.65, lowcut=400, highcut=2600|
    Out.ar(outBus, JPverb.ar(In.ar(inBus, 2), decay, damp, size, diffusion, depth, rate,
        low, mid, high, lowcut, highcut));
}).writeDefFile(thisProcess.nowExecutingPath.dirname);
0.exit;
)
