// SPDX-License-Identifier: GPL-3.0-or-later
// Bell Siphon's two performance patches, derived from the Galdr factory voices.
// Keep the native oscillators and the score's modulated controls in the live graph.
(
var dir = thisProcess.nowExecutingPath.dirname;
var gain = (dir +/+ "../../../ramp_level.scd").load;
var holdGate = (dir +/+ "../../../hold_gate.scd").load;
[false, true].do { |choir|
    var name = if(choir, { \galdrBellChoir }, { \galdrBellOrgan });
    SynthDef(name, { |out=0, freq=440, gate=1, amp=0.1, pan=0|
        var key = holdGate.(gate), limit = SampleRate.ir * 0.47;
        var env = EnvGen.ar(Env.adsr(\attack.kr(if(choir,0.8,0.05)), 0.1, 1,
            \release.kr(if(choir,2,0.4)), curve: \lin), key);
        var pitch = if(choir, { freq * (LFNoise2.kr(0.8)*0.0195).midiratio }, { freq });
        var hz2 = pitch * ((12 * \osc2Oct.kr(if(choir,0,1))) + \osc2Semi.kr(if(choir,7,0))).midiratio;
        var sig = GaldrOsc.ar(pitch, \osc1Wave.kr(if(choir,5,1)), if(choir,3,1),
            if(choir,10,12), if(choir,0.8,0.7), 0.5, if(choir,0.3,0.5), \osc1Lvl.kr(if(choir,0.8,0.7)),
            hz2, \osc2Wave.kr(if(choir,5,2)), 1, 12, 0.7, if(choir,0.5,0.3), if(choir,0.8,0.5),
            \osc2Lvl.kr(if(choir,0.5,0.45)));
        var hz = \cutoff.kr(if(choir,1000,5000)), room, wet, mix, pre, tail, level, scatter, pole;
        var revSize = \revSize.kr(if(choir,0.85,0.9)).clip(0,1);
        var revDamp = \revDamp.kr(0.3).clip(0,1);
        var revMix = \revMix.kr(0.5).clip(0,1);
        if(choir, {
            var vowel = \vowel.kr(0.4).clip(0,1)*4;
            var bands = [[800,400,350,450,325],[1150,1600,1700,800,700],[2900,2700,2700,2830,2700]];
            hz = hz * (2 ** (SinOsc.kr(0.1)*0.45));
            sig = sig.collect { |x|
                var input=x.tanh;
                Mix(bands.collect { |band,i|
                    var lo = Select.kr(vowel,band), hi = Select.kr(vowel+1,band);
                    var f = (lo + ((hi-lo)*vowel.frac)) * hz/1000;
                    BPF.ar(input,f.clip(20,limit),1/7.2)*(0.5**i)
                }) * 10.8
            }
        }, {
            var sub = Pulse.ar(pitch*0.5) * \subLvl.kr(0.5);
            hz = (hz * (2 ** (((freq.cpsmidi-60)/12)*0.3))).clip(20,limit);
            sig = sig.collect { |x| BLowPass.ar(BLowPass.ar((x+sub).tanh,hz,0.5),hz,0.5) }
        });
        sig = sig * env * 0.22;
        sig = sig.collect { |x,i|
            var drive = 1 + (39 * \distDrive.kr(0.3));
            var input = x * drive;
            var wet = Select.ar(\distType.kr(0), [input.tanh,input.clip2(1)]);
            var filtered = OnePole.ar(wet * 0.8, (-2pi*8000*SampleDur.ir).exp);
            var driven = x + ((filtered-x) * \distMix.kr(1));
            var sweep = SinOsc.kr(0.7,i*pi/2)*0.25*0.007;
            driven + ((DelayC.ar(driven,0.025,0.012+sweep)-driven) * \chorusMix.kr(if(choir,0,0.25)))
        };
        // The same eight reflections as the factory room; neither patch uses a tempo delay.
        room = LocalIn.ar(8);
        wet = [room[0]-room[2]+room[4]-room[6], room[1]-room[3]+room[5]-room[7]] * 0.35;
        pre = if(choir,0.06,0.05);
        mix = DelayN.ar(Mix(sig)*0.5,pre,pre);
        mix = [142,379,613].inject(mix,{ |x,n|
            var sec=n/44100; AllpassN.ar(x,sec,sec,sec*6.907755/(0.68.log.neg))
        });
        tail = 0.4 * (40 ** revSize);
        scatter = Mix(room)*0.25;
        pole = (-2pi*12000*((1/12)**revDamp)*SampleDur.ir).exp;
        LocalOut.ar([1237,1381,1597,1867,2053,2251,2399,2617].collect { |n,i|
            var sec=n/44100, reflection=room[i]-scatter;
            var v=(reflection * (0.001 ** (sec/tail))) + (mix * [0.25,-0.25].wrapAt(i));
            DelayN.ar(OnePole.ar(v,pole),
                sec,(sec-ControlDur.ir).max(SampleDur.ir))
        });
        sig = LeakDC.ar((((sig*(1-(0.5*revMix)))+(wet*revMix))*if(choir,0.7,0.75)).tanh);
        level = gain.(amp,key).clip(0,1);
        FreeSelf.kr(TDelay.kr(Done.kr(env), (tail + pre + 0.1).clip(0.1,12)));
        DetectSilence.ar(Mix(sig.abs)*level + (1-SetResetFF.kr(Done.kr(env))),0.000025,pre+0.12,doneAction:2);
        OffsetOut.ar(out,Balance2.ar(sig[0],sig[1],pan.clip(-1,1))*level)
    }).writeDefFile(dir)
}
)
