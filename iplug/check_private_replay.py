"""Compare private audio graphs on their actual Core Audio device timeline."""
from bank_render import bundle,run,defs,msg,synth
from pathlib import Path
import os,subprocess,struct,tempfile,re
from array import array

def check(reverse,block=0,pause=False,restart=False,dual=False,capture=False,late_capture=False):
    with tempfile.TemporaryDirectory() as directory:
        work=Path(directory)
        args=[bundle/'MacOS/boustro','--check','--test-live','--test-meter','--mix-test',
              '--private-replay','--replay-swap']
        if late_capture:
            assert capture and not pause and not restart
            args.append('--late-capture')
        if capture:args.append("--capture-replay")
        if dual:args.append("--dual-replay")
        if restart:args.append('--dsp-restart')
        if pause:args.append('--replay-pause')
        if reverse:args.append('--reverse-swap')
        env=dict(os.environ,BOUSTRO_TEST_TAKE=str(work/'take.raw'),BOUSTRO_RECOVERY_TEST=directory)
        env.pop('BOUSTRO_ISOLATED_TEST_PORT',None)
        env['BOUSTRO_TEST_REPLAY_BLOCK']=str(block)
        r=subprocess.run(args+['first-steps'],env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=35)
        log=r.stdout
        assert not r.returncode and 'late 0' in log,(r.returncode,log[-1300:])
        start,duration,cut=map(int,re.search(r'Replay timing (\d+) (\d+) (\d+)',log).groups())
        a,b=map(int,re.search(r'Device origins (\d+) (\d+)',log).groups())
        raw=bytes(8)+(work/'take.raw').read_bytes()
        header=struct.pack('<4sI8sIHHIIHH4sI',b'RIFF',36+len(raw),b'WAVEfmt ',16,3,2,48000,384000,8,32,b'data',len(raw))
        (work/'input.wav').write_bytes(header+raw)
        init=[msg('/d_load',str(defs/'boustroSampleReplay.scsyndef')),
              msg('/b_allocRead',0,str(work/'input.wav'),0,-1)]
        params=('buf',0,'first',1,'frames',len(raw)//8-1)
        voices=[synth('SampleReplay',100,*params,'playFrames',duration)]
        if dual:
            mirror=int(re.search(r'Mirror duration (\d+)',log)[1])
            assert mirror!=duration and mirror>cut+24000-start
            voices.append(synth('SampleReplay',101,*params,'playFrames',mirror,'reverse',1))
        ref=run(work,'reference',[(0,init),(start,voices),(max(cut+60000,610000 if late_capture else 361024) if capture else cut+60000,[msg('/c_set',0,0)])])
        if capture:
            from bank_render import verify_capture
            if late_capture:assert cut>288000,cut
            verify_capture(work,ref,start,cut,553846 if late_capture else 304615)
        old=(work/'out.raw').read_bytes()
        new=(work/'in.raw').read_bytes()
        fft=2048-(block or 64)
        latency=fft if reverse else 0
        anchor=int(re.search(r'Resuming private device at frame (\d+)',log)[1]) if pause or restart else 0
        if restart:
            parked=int(re.search(r'Restarting with suspended DSP at frame (\d+)',log)[1])
            assert parked==anchor>0,(parked,anchor)
        shift=b-a-latency+anchor
        delay=int(re.search(r'Device delay (\d+)',log)[1])
        assert a>0 and b>a and 0<=delay<(block or (1 if reverse else 64))
        assert shift+delay+(0 if reverse else fft)==cut,(shift,delay,cut)
        print("Block",block or "automatic","output compensation",delay,"frames")
        first,last=cut-16000,cut+16000
        assert len(old)//8>=cut+latency-anchor and len(new)//8>=last-shift,(len(old)//8,cut+latency-anchor,len(new)//8,last-shift)
        def mix(data,offset):
            samples=array('f',data)
            return [samples[i] if 0<=i<len(samples) else 0 for i in range(2*(first-offset),2*(last-offset))]
        live=array('f',(x+y for x,y in zip(mix(old,anchor-latency),mix(new,shift))))
        reference=array('f',ref[8*first:8*last])
        assert any(reference) and len(reference)==64000
        mismatch=[i//2-16000 for i,(x,y) in enumerate(zip(live,reference)) if x!=y]
        assert not mismatch,(len(mismatch),mismatch[:3],mismatch[-3:])
        print('Matched 32000 live stereo frames', 'removing' if reverse else 'adding','FFT latency')
if __name__=='__main__':
    for n in (0,64,128):
        for pause,restart in ((False,False),(True,False),(False,True)):
            for reverse in (False,True):
                check(reverse,n,pause,restart)
