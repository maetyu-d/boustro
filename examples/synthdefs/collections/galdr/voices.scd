// SPDX-License-Identifier: GPL-3.0-or-later
// Galdr by Andrea De Murtas. boustro adaptation for one gated scsynth note.
(
var dir = thisProcess.nowExecutingPath.dirname;
var gain = (dir +/+ "../../ramp_level.scd").load;
var holdGate = (dir +/+ "../../hold_gate.scd").load;
var patches = (dir +/+ "presets.scd").load;
patches.do { |item|
    var name = item[0], patch = item[1];
    SynthDef(name, { |out=0, freq=440, gate=1, amp=0.1, pan=0|
        var c = { |key, default| NamedControl.kr(key, patch[key] ? default) };
        var blend = { |a,b,m| a + ((b-a) * m.clip(0,1)) };
        var bpm = \bpm.kr(120).clip(20,999);
        var period = { |sync,free|
            Select.kr(sync.clip(0,9), [free] ++ ([8,4,2,1,0.5,1/3,0.25,1/6,0.125] * (60/bpm)))
        };
        var lfo = { |prefix,rate|
            var k = { |s,d| c.((prefix ++ s).asSymbol,d) };
            var hz = period.(k.("Sync",0),k.("Rate",rate).clip(0.02,20).reciprocal).reciprocal;
            var ph = LFSaw.kr(hz,1).range(0,1);
            Select.kr(k.("Shape",0).clip(0,4), [
                (ph*2pi).sin, ((ph-0.5).abs*4)-1, (ph*2)-1, (ph<0.5)*2-1, LFNoise0.kr(hz)
            ])
        };
        var key = holdGate.(gate);
        var env = { |a,d,s,r| Env.adsr(a.clip(0.001,8),d.clip(0.001,8),
            s.clip(0,1),r.clip(0.001,12),curve:\lin) };
        var amplitude = EnvGen.ar(env.(c.(\attack,0.005),c.(\decay,0.1),c.(\sustain,0.8),c.(\release,0.25)), key);
        var filterEnv = EnvGen.kr(env.(c.(\fAttack,0.005),c.(\fDecay,0.15),c.(\fSustain,0.5),c.(\fRelease,0.3)), A2K.kr(key));
        var env3 = EnvGen.kr(env.(c.(\env3A,0.01),c.(\env3D,0.2),c.(\env3S,0.7),c.(\env3R,0.3)), A2K.kr(key));
        var lfo1=lfo.("lfo1",5), lfo2=lfo.("lfo2",0.5);
        var vel=\velocity.kr(0.8).clip(0,1), pressure=\pressure.kr(0).clip(0,1);
        var sources=[0,lfo1,lfo2,filterEnv,env3,vel,\wheel.kr(0).clip(0,1),pressure,Rand(-1,1)];
        var slots=Array.fill(8,{ |i|
            var n=(i+1).asString;
            [Select.kr(c.(("modSrc"++n).asSymbol,0).clip(0,8),sources)
                * c.(("modAmt"++n).asSymbol,0).clip(-1,1), c.(("modDst"++n).asSymbol,0)]
        });
        var mod={ |dest| Mix(slots.collect { |slot| slot[0] * ((slot[1]-dest).abs < 0.5) }) };
        var limit=SampleRate.ir*0.47;
        var base=Lag.kr(freq.clip(8,20000),c.(\glide,0).clip(0,1)*6.9078);
        var drift=LFNoise2.kr(0.8)*c.(\driftAmt,0).clip(0,1)*0.13;
        var pitch=base * ((mod.(1)*12) + drift + \bend.kr(0).clip(-48,48)).midiratio;
        var vibrato=(lfo1*c.(\lfo1Depth,0)).midiratio;
        var stack={ |i|
            var k={ |s,d| c.(("osc"++i++s).asSymbol,d) };
            var semis=if(i==2,{k.("Semi",0).clip(-12,12)},{0});
            [pitch*vibrato*((k.("Oct",0).clip(-2,2)*12)+semis).midiratio,k.("Wave",0),
                k.("Uni",1),k.("Det",12),k.("Spread",0.7),k.("PW",0.5)+(mod.(6+i)*0.45),
                k.("Morph",0.5)+mod.(4+i),k.("Lvl",if(i==1,{0.8},{0}))]
        };
        var sig=GaldrOsc.performList(\ar,stack.(1)++stack.(2)++[c.(\fmAmt,0)+mod.(9),c.(\oscSync,0)]);
        var subHz=pitch*(0.5**(1+c.(\subOct,0).clip(0,1)));
        var sub=Select.ar(c.(\subWave,0),[SinOsc.ar(subHz),Pulse.ar(subHz)])*c.(\subLvl,0).clip(0,1);
        var noise=Select.ar(c.(\noiseType,0),[WhiteNoise.ar,PinkNoise.ar])
            * (c.(\noiseLvl,0)+mod.(10)).clip(0,1)*0.7;
        var qNorm=(c.(\resonance,0.2)+mod.(3)).clip(0,1), rq=(0.5+(qNorm*7.5)).reciprocal;
        var tracking=(base.cpsmidi-60)/12*c.(\keytrack,0);
        var shift=2**((filterEnv*c.(\fEnvAmt,0)*4)+(lfo2*c.(\lfo2Depth,0)*3)+(mod.(2)*4)+(pressure*1.2)+tracking);
        var hz=(c.(\cutoff,12000)*shift).clip(20,limit), type=c.(\filterType,0);
        var vowel=(c.(\vowel,0)+mod.(4)).clip(0,1)*4;
        var bands=[[800,400,350,450,325],[1150,1600,1700,800,700],[2900,2700,2700,2830,2700]].collect { |f|
            (blend.(Select.kr(vowel,f),Select.kr(vowel+1,f),vowel.frac)*hz/1000).clip(20,limit)
        };
        var dType=c.(\distType,0), drive=1+(39*c.(\distDrive,0.3).clip(0,1));
        var dTone=c.(\distTone,8000).clip(50,limit), dMix=c.(\distMix,1);
        var bits=c.(\crushBits,16).round.clip(2,16), rate=c.(\crushRate,1).round.clip(1,50);
        var ring=SinOsc.ar((c.(\rmFreq,250)*(2**(2*mod.(11)))).clip(1,limit));
        var hzT=period.(c.(\tremSync,0),c.(\tremRate,13).clip(0.5,30).reciprocal).reciprocal;
        var trem=Select.kr(c.(\tremShape,0),[1-LFPulse.kr(hzT),SinOsc.kr(hzT,pi/2).range(0,1).neg+1]);
        var delayMix=(c.(\delayMix,0)+mod.(13)).clip(0,1), revMix=(c.(\revMix,0.25)+mod.(14)).clip(0,1);
        var delayTime=period.(c.(\delaySync,0),c.(\delayTime,0.45)).clip(0.02,2);
        var decayTime=0.4*(40**c.(\revSize,0.8).clip(0,1));
        var pre=c.(\revPre,0.02).clip(0,0.25), width=c.(\revWidth,1).clip(0,1);
        var shimmer=c.(\revShimmer,0).clip(0,1);
        var tail,finished,feedback,lines,wet,input,diffused,room,shimmerIn;
        // GaldrVoice's driven stereo filter; track the carrier before oscillator octave offsets.
        sig=((sig+sub+noise)*(1+(7*c.(\filterDrive,0).clip(0,1)))).tanh;
        sig=sig.collect { |x|
            var lp=BLowPass.ar(x,hz,rq);
            var formants=Mix(bands.collect { |f,i| BPF.ar(x,f,(4+(8*qNorm)).reciprocal)*(0.5**i) })
                *(4+(8*qNorm))*1.5;
            Select.ar(type.clip(0,4),[BLowPass.ar(lp,hz,rq),lp,BHiPass.ar(x,hz,rq),
                BPF.ar(x,hz,rq)/rq,formants])
        } * amplitude * (0.1+(vel*0.15)) * (1+(0.4*pressure));
        sig=sig+GaldrSnow.ar(c.(\bzDensity,20),c.(\bzSize,0.08),c.(\bzPitch,900),c.(\bzSpread,0.5),
            (c.(\bzLvl,0)+mod.(15)).clip(0,1)*amplitude);
        sig=sig.collect { |x|
            var v=x*drive, wet=Select.ar(dType.clip(0,3),[v.tanh,v.clip2(1),(v*pi/2).sin,
                v.sign*(1-v.abs.neg.exp)]);
            var crushed;
            x=blend.(x,OnePole.ar(wet*0.8,(-2pi*dTone*SampleDur.ir).exp),dMix);
            crushed=Select.ar(rate>1,[x,Latch.ar(x,Impulse.ar(SampleRate.ir/rate))]).round(2**(1-bits));
            x=blend.(x,crushed,c.(\crushMix,1)*((bits<16)+(rate>1)).clip(0,1));
            blend.(x,x*ring,c.(\rmMix,0))
        };
        sig=sig.collect { |x,i|
            var sweep=SinOsc.kr(c.(\chorusRate,1.2).clip(0.1,10),i*pi/2)*c.(\chorusDepth,0.25).clip(0,1)*0.007;
            blend.(x,DelayC.ar(x,0.025,0.012+sweep),c.(\chorusMix,0))
        } * (1-(trem*(c.(\tremDepth,0)+mod.(12)).clip(0,1))).lag(0.002);
        // Local feedback is one server block old. Subtract it from each tap length.
        // Allocate both stereo delay lines to the requested initial time (or explicit ceiling).
        feedback=LocalIn.ar(10);
        lines=Array.fill(2,{ |i|
            DelayC.ar(sig[i]+(feedback[i]*c.(\delayFb,0.4).clip(0,0.95)),
                \delayMax.ir(0).max(delayTime).clip(0.02,2), (delayTime-ControlDur.ir).max(SampleDur.ir))
        });
        // Feed-forward path includes the feedback block so the first echo lands on time.
        sig=sig+(feedback.keep(2)*delayMix);
        room=feedback.copyRange(2,9);
        wet=[room[0]-room[2]+room[4]-room[6],room[1]-room[3]+room[5]-room[7]]*0.35;
        input=DelayC.ar(Mix(sig)*0.5,0.25,pre);
        diffused=[142,379,613].inject(input,{ |x,samples|
            var sec=samples/44100;
            AllpassN.ar(x,sec,sec,sec*6.907755/(0.68.log.neg))
        });
        shimmerIn=PitchShift.ar(Mix(wet)*0.5,0.09,2);
        diffused=diffused+(shimmerIn*shimmer*0.7);
        LocalOut.ar(lines ++ [1237,1381,1597,1867,2053,2251,2399,2617].collect { |len,i|
            var sec=len/44100, reflection=room[i]-(Mix(room)*0.25);
            var v=(reflection*(0.001**(sec/decayTime)))+(diffused*[0.25,-0.25].wrapAt(i));
            var damp=12000*((1/12)**c.(\revDamp,0.3).clip(0,1));
            DelayN.ar(OnePole.ar(v,(-2pi*damp*SampleDur.ir).exp),sec,(sec-ControlDur.ir).max(SampleDur.ir))
        });
        sig=(sig*(1-(0.5*revMix)))+([blend.(Mix(wet)*0.5,wet[0],width),blend.(Mix(wet)*0.5,wet[1],width)]*revMix);
        sig=LeakDC.ar((sig*c.(\gain,0.8).clip(0,1)).tanh);
        finished=Done.kr(amplitude);
        // Retain audible echoes after key-up. A hard limit also bounds high-feedback presets.
        tail=(decayTime*(revMix>0.001)+(delayTime*6*(delayMix>0.001))+pre+0.1).clip(0.1,12);
        FreeSelf.kr(TDelay.kr(finished,tail));
        DetectSilence.ar(Mix(sig.abs)+(1-SetResetFF.kr(finished)),0.00025,
            (delayTime*(delayMix>0.001)).max(pre+0.12),doneAction:2);
        OffsetOut.ar(out,Balance2.ar(sig[0],sig[1],pan.clip(-1,1)) * gain.(amp,key).clip(0,1))
    }).writeDefFile(dir)
}
)
