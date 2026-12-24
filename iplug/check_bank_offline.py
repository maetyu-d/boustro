"""Offline native SuperCollider regression for concurrent recording and wet mix."""
from bank_render import (Path,math,struct,subprocess,tempfile,wave,array,bundle,sc,defs,
                         rate,cut,frames,string,msg,synth,read,run)

with tempfile.TemporaryDirectory() as folder:
    path = Path(folder)
    with wave.open(str(path/'input.wav'),'wb') as w:
        w.setparams((2,2,rate,0,'NONE',''))
        w.writeframes(array('h',(int(1300*math.sin(i*f)) if i<17000 else 0
                         for i in range(5*rate) for f in (.071,.097))).tobytes())
    with wave.open(str(path/'source.wav'),'wb') as w:
        w.setparams((2,2,rate,0,'NONE',''))
        w.writeframes(array('h',(int(3200*math.sin(i*f)) for i in range(frames)
                                 for f in (.037,.055))).tobytes())
    # A clustered reader can be scheduled before the edit but silent until after it.
    for reverse in (0,1):
        start=cut+1737
        first=cut-2222
        init=[msg('/d_load',str(defs/('boustro'+n+'.scsyndef')))
              for n in ('SampleReplay','SampleResume','BusReplay','BusMix')]
        init.append(msg('/b_allocRead',0,str(path/'source.wav'),0,-1))
        params=('buf',0,'first',67,'frames',64000,'playFrames',128000,'reverse',reverse)
        end=(frames,[msg('/c_set',0,0)])
        ref=run(path,'direct',[(0,init),(start,[synth('SampleReplay',100,*params)]),end])
        waiting=(first,[synth('BusReplay',100,*params,'inBus',10,'waitFrames',start-first),
                        synth('BusMix',101,'inBus',10)])
        delayed=run(path,'delayed',[(0,init),waiting,end])
        change=(cut,[msg('/n_run',100,0),synth('SampleResume',102,*params,'elapsed',cut-start)])
        resumed=run(path,'pending',[(0,init),waiting,change,end])
        # OffsetOut can leave either sign of zero outside the playing interval.
        firstByte,lastByte=start*8,(start+128000)*8
        assert any(ref[firstByte:lastByte])
        for pcm in (ref,delayed,resumed):
            assert len(pcm)==len(ref)
            assert not any(array('f',pcm[:firstByte]+pcm[lastByte:])),('non-silent padding',reverse)
            assert pcm[firstByte:lastByte]==ref[firstByte:lastByte],('pending replay',reverse)
    print('Pending clustered readers match direct playback in both directions')
    def replay(reverse, length, duration, resume):
        start=147
        common=('buf',0,'first',67,'frames',length,'playFrames',duration,'reverse',reverse)
        init=[msg('/d_load',str(defs/'boustroSampleReplay.scsyndef')),
              msg('/d_load',str(Path(__file__).resolve().with_name('boustroSampleResume.scsyndef')))]
        init.append(msg('/b_allocRead',0,str(path/'source.wav'),0,-1))
        events=[(0,init),(start,[synth('SampleReplay',100,*common)])]
        if resume:
            events.append((cut,[msg('/n_run',100,0),synth('SampleResume',101,*common,'elapsed',cut-start)]))
        events.append((frames,[msg('/c_set',0,0)]))
        return run(path,'play',events)
    for reverse in (0,1):
        for length,duration in [(96000,96000),(64000,128000),(145037,81347),(63217,104543)]:
            original=replay(reverse,length,duration,False)
            resumed=replay(reverse,length,duration,True)
            end=(147+duration)*8
            # OffsetOut can pad with either sign of floating-point zero.
            for output in (original,resumed):
                assert not any(array('f',output[end:])), (reverse,length,duration)
            assert any(original[cut*8:end]) and original[:end]==resumed[:end], (reverse,length,duration,
                next((i//8 for i,(a,b) in enumerate(zip(original,resumed)) if a!=b),None))
    print("Eight interrupted sample replays matched the original SynthDef")
    load = [msg('/d_load',str(defs/('boustro'+n+'.scsyndef')))
            for n in ('SampleClock','SampleRecord','Echo')]
    def recorder(start, slot=0):
        return [synth('SampleClock',200,'clockBus',8),
                synth('SampleRecord',201,'buf',slot,'first',start+1,'frames',frames-start,'prior',6,'clockBus',8)]
    def wet(i):
        return synth('Echo',100+i,'inBus',2,'outBus',0,'delaySeconds',[.25,.375][i],'decaySeconds',8.)
    def render(name, voices, split=False):
        bank = path/(name+'-bank.wav')
        init = load+[msg('/b_alloc',0,frames+1,2)]+[wet(i) for i in voices]+recorder(0)
        events = [(0,init)]
        shared = split == 'shared'
        if shared:
            # Move only the prefix into the other client's already-writing buffer.
            init.append(msg('/b_alloc',1,frames+1,2))
            events += [(cut,[msg('/n_free',201), *recorder(cut,1)]),
                       (cut+12000,[msg('/b_gen',1,'copy',0,0,0,cut+1)])]
        elif split:
            prefix = path/'prefix.wav'
            events += [(cut,[msg('/n_free',201),msg('/b_write',0,str(prefix),'wav','float',cut+1,0,0),
                             msg('/b_alloc',1,frames+1,2),msg('/b_free',0),msg('/b_alloc',0,frames+1,2),*recorder(cut)]),
                       (cut+12000,[msg('/b_read',0,str(prefix),0,cut+1,0,0)])]
        events += [(frames+256,[msg('/b_write',int(shared),str(bank),'wav','float',frames+1,0,0)]),
                   (frames+512,[msg('/c_set',0,0)])]
        audio = run(path,name,events)
        return audio[:8*frames],read(bank)[8:8*(frames+1)]
    ref, take = render('ref',[0,1])
    test, copied = render('split',[0,1],True)
    assert len(copied)==len(take)==len(ref)==8*frames and ref==test
    assert any(take[:cut*8]) and any(take[cut*8:])
    assert ref==take, "Recording differs from output"
    assert take==copied, next(i//8 for i,(a,b) in enumerate(zip(take,copied)) if a!=b)
    shared_mix, shared_take = render('shared',[0,1],'shared')
    assert shared_mix == ref and shared_take == take
    print('Shared stereo prefix copy matched',frames,'frames')
    print('Recording matched across prefix replacement',frames,'stereo frames')
    left,right = [array('f',render('tail'+str(i),[i])[0]) for i in range(2)]
    assert all(max(map(abs,a[2*cut:]))>1e-6 for a in (left,right))
    assert array('f',(a+b for a,b in zip(left,right))).tobytes()==ref
    print('Independent returns sum exactly to stereo reference',frames,'frames')


    # Separate processes replay two halls with staggered starts and no new
    # input after frame 17000. Reveal both at the same score boundary.
    def halls(name, voices, recover):
        init = [msg('/d_load',str(defs/('boustro'+n+'.scsyndef')))
                for n in ('DiffuseHall','PartInput')]
        init.append(msg('/cmd','boustroState1',0,174923))
        init.append(msg('/g_new',900,1,0))
        if recover:
            init.append(synth('PartInput',901,'scratch',64))
        events = [(0,init)]
        # Each NHHall draws once from the server RNG at creation. Keep the
        # original draw order in isolated renders by feeding unused halls silence.
        for i in range(2):
            events.append((i*8192,[msg('/s_new','boustroDiffuseHall',100+i,1,900,
                'inBus',2 if i in voices else 12,'outBus',0,'midDecay',21-3*i,'bassDecay',21)]))
        if recover:
            events.append((cut,[msg('/n_free',901)]))
        events.append((frames,[msg('/c_set',0,0)]))
        return run(path,name,events)[:frames*8]
    full = halls('uninterrupted',[0,1],False)
    returns = []
    for i in range(2):
        standalone = halls('standalone'+str(i),[i],False)
        cold = halls('cold'+str(i),[i],True)
        assert not any(cold[:cut*8])
        assert cold[cut*8:]==standalone[cut*8:], ('individual return mismatch',i)
        signal = array('f',cold[cut*8:])
        assert len(signal)==2*(frames-cut) and all(map(math.isfinite,signal)) and max(map(abs,signal))>1e-6
        returns.append(signal)
    combined = array('f',(a+b for a,b in zip(*returns)))
    assert combined.tobytes()==full[cut*8:], 'overlapping hall mismatch'
    print('Cold overlapping halls match uninterrupted mix',frames-cut,'stereo frames')
