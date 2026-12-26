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
    onset = Select.ar(\latency.ir(0) > 0, [onset, DelayN.ar(onset, 0.2, (\latency.ir(0) + 0.25) * SampleDur.ir)]);
    index = Phasor.ar(onset, 1, 0, 16777215) - 1;
    active = (PulseCount.ar(onset) > 0) * (index < frames);
    mix = In.ar(0, 2) - In.ar(prior, 2);
    // Frame zero is a sink for inactive frames on either block edge.
    BufWr.ar(mix, buf, (first + index) * active, loop: 0);
    Line.kr(0, 1, (frames + \latency.ir(0) + (3 * BlockSize.ir)) * SampleDur.ir, doneAction: 2);
}).writeDefFile(dir);
SynthDef(\boustroSampleReplay, { |buf, first, frames, playFrames, reverse=0|
    var step = frames / playFrames;
    var phase = Phasor.ar(0, step, 0, frames + (BlockSize.ir * step * 4) + 1);
    var signal = BufRd.ar(2, buf, first + Select.ar(reverse, [phase, frames - 1 - phase]).clip(0, frames - 1), 0, 2);
    OffsetOut.ar(0, signal * (phase < frames));
    Line.kr(0, 1, (playFrames + (3 * BlockSize.ir)) * SampleDur.ir, doneAction: 2);
}).writeDefFile(dir);
// Offset only the command impulse. The tapped audio is already on the server
// timeline. Offsetting the processor output would shift a live input twice.
SynthDef(\boustroSpectralCue, { |bus, code, amount|
    OffsetOut.ar(bus, Impulse.ar(0) * [code, amount]);
    Line.kr(0, 1, 3 * ControlDur.ir, doneAction: 2);
}).writeDefFile(dir);
SynthDef(\boustroSpectral, { |out, input, donor, previous, cue, decay=2, after=0|
    var x = In.ar(input);
    var cmd = In.ar(cue, 2), pulse = cmd[0] > 0;
    // The upper bits carry the stereo tap number. Keep reading the previous
    // tap until the cue sample, even though n_set runs at the block boundary.
    var code = Gate.ar(cmd[0], pulse), amount = Gate.ar(cmd[1], pulse);
    var mode = code % 8, useNew = ((code - mode) - (donor * 8)).abs < 0.5;
    var y = Select.ar(useNew, [In.ar(previous + out), In.ar(donor + out)]);
    var ready = Sweep.ar(pulse, SampleRate.ir) >= after;
    var freqs = Array.geom(49, 55, 2 ** (1/6));
    // Complementary bands telescope to x. No block delay or FFT window
    // on the through path. Compare magnitudes with matched detector poles.
    var split = { |sig|
        var edges = [DC.ar(0)] ++ LPF.ar(sig, freqs) ++ [sig];
        edges.drop(1) - edges.drop(-1)
    };
    var a = split.(x), b = split.(y);
    var levels = { |bands| Amplitude.ar(bands, 0.004, 0.065) };
    var ax = levels.(a), ay = levels.(b);
    var morph = Mix(a * ((ay - ax) / ax.max(0.00001)).clip(-1, 5));
    // Pool adjacent bands for a broader vocoder envelope.
    var env = Mix(a.clump(5).collect { |group, i|
        var level = ay.clump(5)[i].sum;
        Mix(group) * (level * 12).tanh
    });
    // Constant-Q analysis for the additive voices. Retain independent
    // peaks so one loud partial cannot erase a quieter one.
    var pitches = Array.geom(97, 55, 2 ** (1/12));
    var peaks = Amplitude.ar(BPF.ar(y, pitches, 0.055), 0.004, 0.045);
    var capture = ((mode - 3).abs < 0.5) * ready;
    var held = Latch.ar(peaks, capture * (pulse + (HPZ1.ar(capture) > 0)));
    var history = Amplitude.ar(peaks, 0.003, decay);
    var tones = SinOsc.ar(pitches, Array.fill(pitches.size, { |i| i * 2.39996 % 6.28318 }));
    var frozen = Mix(tones * held) * 0.58;
    var memory = Mix(tones * history) * 0.58;
    // Slew the residual gains, never the audio. This avoids discontinuities
    // during a held note without shifting dry onsets or other playheads.
    var weight = { |n| ((mode - n).abs < 0.5) * amount };
    Out.ar(out, ((env - x) * Lag.ar(weight.(1), 0.006))
        + (morph * Lag.ar(weight.(2), 0.006))
        + ((frozen - x) * Lag.ar(weight.(3) * ready, 0.006))
        + ((memory - x) * Lag.ar(weight.(4), 0.006)));
}).writeDefFile(dir);
// DelayN truncates seconds to whole samples. Bias by a quarter sample so
// float conversion near the lower edge never truncates one sample early.
// One final alignment stage for this client only. Other server clients and
// input taps retain their original timebase. All delays are integer frames.
SynthDef(\boustroAlign, { |prior|
    var base = In.ar(prior, 2);
    ReplaceOut.ar(0, base + DelayN.ar(In.ar(0, 2) - base, 0.2, (\frames.ir(0) + 0.25) * SampleDur.ir));
}).writeDefFile(dir);

[8, 16, 32, 64, 0].do { |bands|
    var name = if(bands == 0, { "boustroFFT" }, { "boustroClassic" ++ bands });
    SynthDef(name.asSymbol, { |input, donor, other, cue, token, out|
        var x = In.ar(input + out), y = In.ar(donor + out);
        var id = In.ar(cue), pulse = id > 0, selected = Gate.ar(id, pulse);
        var gain = ((selected - token).abs < 0.5) * \amount.ir(1);
        var stop = pulse * ((id - token).abs > 0.5);
        var frames = \frames.ir(0);
        var delay = { |a, n| Select.ar(n > 0, [a, DelayN.ar(a, 0.2, (n + 0.25) * SampleDur.ir)]) };
        var elapsed = Sweep.ar(pulse, SampleRate.ir);
        var freeze = \freeze.ir(-1);
        var wet, residual;
        if(bands > 0, {
            var alt = In.ar(other + out);
            var lo = \low.ir(80), hi = \high.ir(10000);
            var centers = Array.fill(bands, { |i| lo * ((hi / lo) ** (i / (bands-1))) });
            var targets = Array.fill(bands, { |i| NamedControl.ir(("f" ++ i).asSymbol, 440) });
            var rq = (((hi / lo) ** (0.5 / (bands-1))) * 2 - 2) * \width.ir(1);
            var detectors = BPF.ar(Array.fill(bands, { |i| if(i.even, y, alt) }), centers, rq);
            var levels = Amplitude.ar(detectors, \attack.ir(0.004), \release.ir(0.065));
            var tracking = (freeze < 0) + (elapsed < freeze);
            var drive = \drive.ir(16);
            var weights = Array.fill(bands, { |i| \tilt.ir(0) * ((i / (bands-1)) - 0.5) });
            wet = Mix(BPF.ar(x, targets, rq) * (Gate.ar(levels, tracking) * drive).tanh * weights.dbamp);
            residual = delay.((wet - x) * Lag.ar(gain, 0.004), frames);
        }, {
            var n = \size.ir(1024);
            var window = Select.kr(n > BlockSize.ir, [-1, 0]);
            var a = FFT(LocalBuf(n), x, 0.5, window);
            var b = FFT(LocalBuf(n), y, 0.5, window);
            var hold = (freeze >= 0) * (A2K.kr(elapsed) >= freeze.max(n));
            b = PV_MagFreeze(b, hold);
            b = PV_MagSmear(b, \smear.ir(3));
            b = PV_BinShift(b, \stretch.ir(1), \bins.ir(0), 1);
            b = PV_MagClip(b, n * (2 / \drive.ir(64).max(1)));
            wet = IFFT(PV_MagMul(a, b), window) * (\drive.ir(64) / n);
            wet = delay.(wet, frames - (n - BlockSize.ir));
            residual = (wet - delay.(x, frames)) * delay.(Lag.ar(gain, 0.004), frames);
        });
        Out.ar(out, residual);
        // Let the delayed crossfade drain before retiring a replaced graph.
        FreeSelf.kr(TDelay.kr(T2K.kr(stop), frames * SampleDur.ir + 0.015));
    }).writeDefFile(dir);
};
// SPDX-License-Identifier: GPL-3.0-or-later
// Echo and cavern reverb adapted from Galdr by Andrea De Murtas. One instance
// serves every note of an instrument on a part, so voices can end with their notes.
SynthDef(\boustroGaldrRoom, { |out=0, boustroEchoBus, boustroRoomBus, pan=0, bpm=120|
    var blend = { |a,b,m| a + ((b-a) * m.clip(0,1)) };
    var echoIn = In.ar(boustroEchoBus, 2), roomIn = In.ar(boustroRoomBus, 1);
    var beats = [8,4,2,1,0.5,1/3,0.25,1/6,0.125] * (60/bpm.clip(20,999));
    var revMix = \revMix.kr(0.25).clip(0,1);
    var delayTime = Select.kr(\delaySync.kr(0).clip(0,9), [\delayTime.kr(0.45)] ++ beats).clip(0.02,2);
    var decayTime = 0.4*(40**\revSize.kr(0.8).clip(0,1));
    var pre = \revPre.kr(0.02).clip(0,0.25), width = \revWidth.kr(1).clip(0,1);
    var damp = 12000*((1/12)**\revDamp.kr(0.3).clip(0,1));
    var feedback = LocalIn.ar(10), echoes = feedback.keep(2), room = feedback.copyRange(2,9);
    var lines, wet, input, diffused;
    // Local feedback is one server block old. Subtract it from each tap length.
    lines = Array.fill(2, { |i|
        DelayC.ar(echoIn[i]+(echoes[i]*\delayFb.kr(0.4).clip(0,0.95)), 2,
            (delayTime.lag(0.05)-ControlDur.ir).max(SampleDur.ir))
    });
    wet = [room[0]-room[2]+room[4]-room[6], room[1]-room[3]+room[5]-room[7]]*0.35;
    // Voices send placed echoes. Undo that placement's centre gain for the tank.
    input = DelayC.ar(roomIn+(Mix(echoes)*0.5*2.sqrt*revMix), 0.25, pre.lag(0.05));
    diffused = [142,379,613].inject(input, { |x,samples|
        var sec = samples/44100;
        AllpassN.ar(x, sec, sec, sec*6.907755/(0.68.log.neg))
    });
    diffused = diffused+(PitchShift.ar(Mix(wet)*0.5, 0.09, 2)*\revShimmer.kr(0).clip(0,1)*0.7);
    LocalOut.ar(lines ++ [1237,1381,1597,1867,2053,2251,2399,2617].collect { |len,i|
        var sec = len/44100, reflection = room[i]-(Mix(room)*0.25);
        var v = (reflection*(0.001**(sec/decayTime)))+(diffused*[0.25,-0.25].wrapAt(i));
        DelayN.ar(OnePole.ar(v, (-2pi*damp*SampleDur.ir).exp), sec, (sec-ControlDur.ir).max(SampleDur.ir))
    });
    wet = [blend.(Mix(wet)*0.5,wet[0],width), blend.(Mix(wet)*0.5,wet[1],width)];
    Out.ar(out, LeakDC.ar((echoes*(1-(0.5*revMix))) + Balance2.ar(wet[0], wet[1], pan.clip(-1,1))));
}).writeDefFile(dir);
0.exit;
)
