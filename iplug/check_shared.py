"""Launch an isolated scsynth, then verify that another client survives playback."""
from pathlib import Path
import os, re, tempfile
import socket
import struct
import subprocess
import sys
import time

app = Path(__file__).resolve().parents[1] / 'dist/boustro Native.app/Contents'
contents = app / 'Helpers/boustroAudio.app/Contents'
with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
    probe.bind(('127.0.0.1', 0))
    addr = probe.getsockname()

def text(value):
    raw = value.encode()
    return raw + bytes(4-len(raw)%4)

def send(cmd, *values):
    client.send(text(cmd)+text(','+'i'*len(values))+struct.pack('>'+'i'*len(values), *values))

def wait(cmd):
    global observed
    end = time.monotonic()+3
    while time.monotonic()<end:
        packet = client.recv(8192)
        if packet.startswith(text('/n_go')) and struct.unpack_from('>i',packet,len(text('/n_go'))+len(text(packet[8:].split(bytes(1))[0].decode())))[0] >= 1<<26:
            observed=True
        if packet.startswith(text(cmd)):
            return packet
        if packet.startswith(text('/fail')):
            raise RuntimeError(packet)
    raise RuntimeError(cmd)

def query():
    send('/b_getn',0,0,4)
    sentinel=wait('/b_setn')
    assert sentinel.endswith(struct.pack('>iiiffff',0,0,4,.125,-.25,.5,-.75)),sentinel
    send('/n_query', 4567)
    assert wait('/n_info').endswith(struct.pack('>ii', -1, -1))

block=int(os.getenv('BOUSTRO_SHARED_TEST_BLOCK','64'))
assert block in (32,64,128,256)
args = [contents/'MacOS/scsynth','-u',str(addr[1]),'-B',addr[0],'-i','0','-o','2','-D','0','-a','4096','-c','16384','-m','262144','-b','256' if '--tiny-bank' in sys.argv else '4096','-w','256','-z',str(block),'-U',contents/'Resources/plugins']
if '--large-shared-bank' in sys.argv:args+=['-l','4']
with tempfile.TemporaryDirectory() as scratch, tempfile.TemporaryFile() as console, socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as client, subprocess.Popen(args,stdout=console,stderr=subprocess.STDOUT) as server:
    try:
        client.connect(addr)
        client.settimeout(.2)
        for _ in range(60):
            if server.poll() is not None:
                raise RuntimeError("isolated scsynth exited")
            try:
                send('/status')
                wait('/status.reply')
                break
            except (TimeoutError, socket.timeout, ConnectionRefusedError):
                time.sleep(.05)
        else:
            raise RuntimeError("isolated server not responding")
        client.settimeout(3)
        send('/notify',1)
        wait('/done')
        send('/b_alloc',0,32,2)
        wait('/done')
        client.send(text('/b_setn')+text(',iiiffff')+struct.pack('>iiiffff',0,0,4,.125,-.25,.5,-.75))
        send('/g_new',4567,1,0)
        wait('/n_go')
        query()
        checked=0
        for case in sys.argv[1:] or ['first-steps','--structural-test','--switch-test']:
            flags=[case] if case.startswith('--') else []
            if case in ('--wet-bank','--falling-bank','--short-bank'):
                flags=['--switch-test','--resize-bank','--continuous-bank',case]
            if case in ('--reader-first','--pause-bank'):flags=['--dynamic-bank',case]
            if case=='--window-bank':
                flags=['--switch-test','--resize-bank','--continuous-bank','--short-bank',case]
            if case=='--retire-bank':
                flags=['--switch-test',case]
            if case in ('--duration-bank','--shrink-bank','--trim-bank','--early-trim'):
                flags=['--switch-test','--continuous-bank','--duration-bank']
                if case!='--duration-bank':flags.append(case)
            if case=='--latency-bank':
                flags=['--switch-test','--continuous-bank']
            if case=='--continuous-bank':
                flags=['--switch-test','--resize-bank',case]
            if case=='--archive-warm':flags=['--archive-test',case]
            if case=='--archive-writer':flags=['--archive-test',case]
            name='three-speeds' if '--archive-test' in flags else 'first-steps' if flags else case
            if case=='--shared-tails':flags=['--rebuild-test',case]
            if case in ('--long-tail','--tail-test','--rebuild-test','--shared-tails'):
                name='first-reverb'
            observed=False
            command=[app/'MacOS/boustro','--check','--test-live','--test-meter',*flags,name]
            if case in ('--finite-bank','--large-shared-bank'):
                tone=Path(__file__).resolve().parents[1]/'examples/synthdefs/boustroTone.scsyndef'
                command=[app/'MacOS/boustro','--check',case,'--test-meter','--test-import',tone]
            env=dict(os.environ,BOUSTRO_ISOLATED_TEST_PORT=str(addr[1]))
            if case=='--large-shared-bank' and os.getenv('BOUSTRO_GROW_LARGE'):
                command.insert(-2,'--grow-large')
            if case=='--custom-return':
                fixture=Path(scratch)/'fixtureEcho.scsyndef'
                data=(app/'Resources/boustroEcho.scsyndef').read_bytes()
                for key,value in [(b'boustroEcho',b'fixtureEcho'),(b'inBus',b'srcIn'),(b'outBus',b'destFX')]:
                    assert len(key)==len(value) and data.count(key)==1
                    data=data.replace(key,value)
                fixture.write_bytes(data)
                env['BOUSTRO_TEST_RETURN']=str(fixture)
            if case in ('--replay-swap','--reverse-swap'):
                if case=='--reverse-swap':command.insert(-1,'--replay-swap')
                dual=os.getenv('BOUSTRO_DUAL_REPLAY')=='1'
                repeat=os.getenv('BOUSTRO_REPEAT_SWAP')=='1'
                wide=os.getenv('BOUSTRO_WIDE_REPLAY')=='1'
                if wide:
                    assert not dual
                    command.insert(-1,'--wide-replay')
                capture=wide or repeat or os.getenv('BOUSTRO_CAPTURE_REPLAY')=='1'
                if repeat:command.insert(-1,'--repeat-swap')
                if capture:command.insert(-1,'--capture-replay')
                if dual:command.insert(-1,'--dual-replay')
                wet=os.getenv('BOUSTRO_WET_REPLAY')=='1'
                if wet:
                    assert not dual and not capture
                    command.insert(-1,'--wet-replay')
                    delay=Path(__file__).resolve().with_name('boustroReplayDelay.scsyndef')
                    env['BOUSTRO_TEST_RETURN']=str(delay)
            if case=="--large-shared-bank" and os.getenv("BOUSTRO_PAUSE_GROWTH"):
                assert os.getenv("BOUSTRO_COMPARE_GROWTH") and os.getenv("BOUSTRO_GROW_LARGE")
                paused=subprocess.run(command[:-2]+["--pause-growth"]+command[-2:],env=env,text=True,
                                      capture_output=True,timeout=45)
                assert not paused.returncode,(paused.returncode,paused.stderr[-1200:])
                assert "verified 1 · 0 late · 0 dropped" in paused.stderr,paused.stderr[-1200:]
                split=int(re.search(r"Paused growing capture at frame (\d+)",paused.stderr)[1])
                offsets=re.findall(r"Post-resume slot (\d+) offset (-?\d+)",paused.stderr)
                assert offsets==[("148","0"),("152","0"),("156","0")],(split,offsets)
                print("Post-resume recording offsets",offsets)
                paused_pcm=re.search(r"GrowthPCM ([A-Za-z0-9+/=]+)",paused.stdout)[1]
            if case in ('--replay-swap','--reverse-swap','--early-trim') or (
                    case=='--large-shared-bank' and os.getenv('BOUSTRO_COMPARE_GROWTH')):
                from bank_render import msg,read,run,synth,defs
                work=Path(scratch)
                env['BOUSTRO_TEST_TAKE']=str(work/'take.raw')
                client.send(msg('/d_load',str(Path(__file__).with_name('boustroReplayProbe.scsyndef').resolve())))
                wait('/done')
                send('/b_alloc',1,48000*20,2)
                wait('/done')
                client.send(msg('/s_new','boustroReplayProbe',4568,0,0))
                wait('/n_go')
            result=subprocess.run(command,
                env=env,text=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=85)
            log=result.stdout+"\n"+result.stderr
            if result.returncode or "FAILURE IN SERVER" in log:
                print([s for s in log.splitlines() if 'Late dispatch' in s])
                raise RuntimeError((result.returncode,log[-1200:]))
            if case=='--custom-return':
                assert "Verified imported return input" in log, log[-1200:]
                print(next(line for line in log.splitlines() if 'Verified imported return' in line))
            if case in ("--replay-swap","--reverse-swap"):
                expected=0 if (case=="--reverse-swap")!=repeat else 2048-block
                assert f"with latency {expected} · late 0" in log,log[-1200:]
                assert log.count("Armed shared replay gate")==1+int(repeat),log[-3000:]
                print(log[-2400:])
                send('/n_free',4568)
                captured=work/'live.wav'
                client.send(msg('/b_write',1,str(captured),'wav','float',-1,0,0))
                wait('/done')
                send('/b_free',1)
                wait('/done')
                raw=(work/'take.raw').read_bytes()
                start,duration,cut=map(int,re.search(r'Replay timing (\d+) (\d+) (\d+)',log).groups())
                raw=bytes(8)+raw
                header=struct.pack('<4sI8sIHHIIHH4sI',b'RIFF',36+len(raw),b'WAVEfmt ',16,3,2,48000,384000,8,32,b'data',len(raw))
                (work/'input.wav').write_bytes(header+raw)
                live=read(captured)
                init=[msg('/d_load',str(defs/'boustroSampleReplay.scsyndef')),
                      msg('/b_allocRead',0,str(work/'input.wav'),0,-1)]
                params=('buf',0,'first',1,'frames',len(raw)//8-1)
                voices=[synth('SampleReplay',100,*params,'playFrames',duration)]
                if dual:
                    mirror=int(re.search(r'Mirror duration (\d+)',log)[1])
                    assert mirror!=duration and mirror>cut+24000-start
                    voices.append(synth('SampleReplay',101,*params,'playFrames',mirror,'reverse',1))
                if wet:
                    init.append(msg('/d_load',str(delay)))
                    voices.append(synth('ReplayDelay',102,'srcIn',0,'destFX',0))
                extra=[]
                if wide:
                    batches=list(map(int,re.findall(r'Shared resume bundles (\d+)',log)))
                    assert len(batches)==1+int(repeat) and min(batches)>1,batches
                    extra=[(start+128*i,[synth('SampleReplay',100+i,*params,'playFrames',duration)])
                           for i in range(1,64)]
                    print('64 simultaneous readers across bundles',batches)
                reference=run(work,'reference',[(0,init),(start,voices),*extra,(max(cut+60000,610000 if repeat else 361024) if capture else cut+60000,[msg('/c_set',0,0)])])
                def alignment(frame):
                    excerpt=reference[frame*8:(frame+256)*8]
                    offset=live.find(excerpt)
                    assert any(excerpt) and offset>=0 and offset%8==0,(frame,offset)
                    return offset//8-frame
                before,after=alignment(cut-24000),alignment(cut+24000)
                print("Stereo alignment before and after cut",before,after)
                if before!=after:
                    startAt=cut-24000
                    for offset in (before,after):
                        part=live[(startAt+offset)*8:(cut+24000+offset)*8]
                        errors=[i//8-24000 for i,(x,y) in enumerate(zip(part,reference[startAt*8:(cut+24000)*8])) if x!=y]
                        print("Mismatch range at",offset,min(errors),max(errors))
                assert before==after,(before,after)
                if capture:
                    from bank_render import verify_capture
                    recorded=(work/'take.raw.capture').read_bytes()
                    position=(start+before)*8
                    from array import array
                    mon=live[position:position+len(recorded)]
                    ref=reference[start*8:start*8+len(recorded)]
                    for title,x,y in (("Rec vs live",recorded,mon),("Live vs offline",mon,ref)):
                        diffs=[(i//2,a,b) for i,(a,b) in enumerate(zip(array("f",x),array("f",y))) if a!=b]
                        assert x==y,(title,len(diffs),diffs[:2],diffs[-2:])
                    if repeat:
                        firstcut=int(re.search(r"First capture cut (\d+)",log)[1])
                        assert start<firstcut<cut and alignment(firstcut-24000)==before
                    verify_capture(work,reference,start,cut,553846 if repeat else 304615)
                first,last=cut-24000,cut+24000
                actual=live[(first+before)*8:(last+before)*8]
                expected=reference[first*8:last*8]
                if wet:
                    from array import array
                    # Independent dry render. The old server returns only the
                    # second tap while the new one sums dry and first tap.
                    dry=array('f',run(work,'dry',[(0,init),(start,voices[:-1]),(max(cut+60000,610000 if repeat else 361024) if capture else cut+60000,[msg('/c_set',0,0)])]))
                    f32=struct.Struct('<f')
                    def rounded(v):return f32.unpack(f32.pack(v))[0]
                    split=array('f')
                    for i in range(first*2,last*2):
                        a,b=dry[i-8192]*.5,dry[i-16384]*.25
                        if 4096<=i//2-cut<8192:
                            split.append(rounded(dry[i]+a)+b)
                        else:
                            split.append(dry[i]+rounded(a+b))
                    assert any(split[48000:56192]) and any(split[56192:64384])
                    uninterrupted=array('f',expected)
                    delta=max(abs(x-y) for x,y in zip(split,uninterrupted))
                    print("Uninterrupted echo comparison peak difference",delta)
                    assert delta<1e-8
                    expected=split.tobytes()
                if actual!=expected:
                    from array import array
                    diff=[(i//2-24000,abs(x-y)) for i,(x,y) in enumerate(zip(array("f",actual),array("f",expected))) if x!=y]
                    if diff:print("Mismatch",len(diff),diff[0],diff[-1],max(diff,key=lambda x:x[1]))
                assert actual==expected,next(i//8-24000 for i,(x,y) in enumerate(zip(actual,expected)) if x!=y)
                print("Matched 48000 live stereo frames around the latency change")
                assert "Verified active replay" in log,log[-1200:]
                print(next(line for line in log.splitlines() if "Verified active replay" in line))
            if case=="--tiny-bank":
                assert 'Small partition' in log,log[-1200:]
                print(next(line for line in log.splitlines() if 'Small partition' in line))
            if case=="--large-shared-bank":
                if not os.getenv('BOUSTRO_COMPARE_GROWTH'):
                    print(next(line for line in log.splitlines() if 'Verified 520 remapped shared copies' in line))
                assert 'verified 1 · 0 late · 0 dropped' in log,log[-1200:]
                if os.getenv('BOUSTRO_GROW_LARGE'):
                    assert 'Grew rolling bank 128 to 520' in log and 'Verified captures on both sides of live growth' in log
                if os.getenv('BOUSTRO_COMPARE_GROWTH'):
                    assert 'Verified dense checkpoint at ' in log
                    data=re.search(r'GrowthPCM ([A-Za-z0-9+/=]+)',log)
                    assert data
                    import base64
                    from array import array
                    samples=array('f')
                    samples.frombytes(base64.b64decode(data[1],validate=True))
                    samples.byteswap()
                    send('/n_free',4568)
                    captured=work/'growth.wav'
                    client.send(msg('/b_write',1,str(captured),'wav','float',-1,0,0))
                    wait('/done')
                    send('/b_free',1)
                    wait('/done')
                    live=read(captured)
                    offset=live.find(samples.tobytes())
                    assert offset>=0 and offset%8==0,(offset,len(samples))
                    if os.getenv("BOUSTRO_PAUSE_GROWTH"):
                        a=base64.b64decode(paused_pcm,validate=True)
                        b=base64.b64decode(data[1],validate=True)
                        assert len(a)==len(b)==60000*8 and any(a[:split*8]) and any(a[split*8:])
                        if a!=b:
                            mismatches=[f for f in range(60000) if a[f*8:f*8+8]!=b[f*8:f*8+8]]
                            raise AssertionError((split,len(mismatches),mismatches[:5],mismatches[-5:]))
                        print("Matched 60000 stereo frames across shared pause at",split)
                    else:
                        print(data[0])
                    log=log.replace(data[0],'')
                print(log[-500:])
                for offset in range(0,520,16):
                    ids=range(1024+offset,1024+min(520,offset+16))
                    send('/b_query',*ids)
                    reply=wait('/b_info')
                    data=reply[len(text('/b_info'))+len(text(','+'iiif'*len(ids))):]
                    assert len(data)==16*len(ids)
                    for index,slot in enumerate(ids):
                        number,frames=struct.unpack_from('>ii',data,16*index)
                        assert number==slot and frames==0,(slot,number,frames)
            if case=="--finite-bank":
                print(next(line for line in log.splitlines() if '80 simultaneous takes' in line))
                assert 'Chops and repeated hits kept the original take' in log, log[-1200:]
                assert '1100 retained takes matched isolated 24-bit replay' in log,log[-1200:]
                assert "Dense playback · 4 reads" in log and "0 late · 0 dropped" in log,log[-1200:]
                print(next(line for line in log.splitlines() if 'Dense playback' in line))
            if case=="--shared-tails":
                assert "Reconstructed two overlapping shared hall tails" in log and "late 0" in log,log[-1400:]
                print(next(line for line in log.splitlines() if "overlapping shared" in line))
            if case=="--rebuild-test":
                assert "Reconstructed isolated hall tail" in log and "late 0" in log,log[-1400:]
                print(next(line for line in log.splitlines() if "isolated hall tail" in line))
            if case=="--archive-writer":
                assert "recorded new audio" in log and "restored buffers byte for byte" in log,log[-1400:]
                print(next(line for line in log.splitlines() if "Restored writer preserved" in line))
            if case in ("--archive-test","--archive-warm"):
                assert "Heard restored replay" in log and "restored buffers byte for byte" in log,log[-1400:]
                print(next(line for line in log.splitlines() if "Heard restored replay" in line))
            if case=="--pause-bank":
                assert "Shared pause held recording unchanged" in log,log[-1200:]
                print(next(line for line in log.splitlines() if "Shared pause held" in line))
            if case in ("--dynamic-bank","--reader-first","--pause-bank"):
                assert 'late 0' in log and 'Variable take ' in log,log[-1200:]
                print(next(line for line in log.splitlines() if 'Variable take ' in line))
            if case=="--grow-bank":
                assert "Grew rolling bank 2 to 5" in log and "Verified six grown slots" in log and "late 0" in log,log[-1200:]
            if case=="--retire-bank":
                assert "Retired writer without recording hold" in log and "late 0" in log,log[-1200:]
            if case=="--falling-bank":
                assert f"latency {2048-block} to 0" in log,log[-1000:]
            if case=="--latency-bank":
                assert f"latency 0 to {2048-block}" in log, log[-1200:]
            if case=="--early-trim":
                cut=re.findall(r'Shared cut (\d+)',log)
                assert cut and 720000<int(cut[-1])<747692,cut
                assert 'Shared resume bundles 1' in log and 'Armed shared replay gate' in log,log[-2000:]
                send('/n_free',4568)
                captured=work/'live.wav'
                client.send(msg('/b_write',1,str(captured),'wav','float',-1,0,0))
                wait('/done')
                send('/b_free',1)
                wait('/done')
                live=read(captured)
                cut=int(cut[-1])
                origin,start,end=581538,720000,747692
                source=(work/'take.raw').read_bytes()[8:]
                assert len(source)==8*(cut-origin)
                raw=bytes(8)+source[:27693*8]
                header=struct.pack('<4sI8sIHHIIHH4sI',b'RIFF',36+len(raw),b'WAVEfmt ',16,3,2,48000,384000,8,32,b'data',len(raw))
                (work/'input.wav').write_bytes(header+raw)
                init=[msg('/d_load',str(defs/'boustroSampleReplay.scsyndef')),
                      msg('/b_allocRead',0,str(work/'input.wav'),0,-1)]
                voice=synth('SampleReplay',100,'buf',0,'first',1,'frames',27693,'playFrames',end-start)
                replay=run(work,'early',[(0,init),(start,[voice]),(end+256,[msg('/c_set',0,0)])])
                before=source[-8192*8:]
                after=replay[cut*8:(cut+8192)*8]
                assert any(before) and any(after),(any(before),any(after),any(source),any(live),len(source))
                # The dry riff repeats. Select its occurrence in the cut
                # window and compare both sides with one common offset.
                anchor=live.find(after[:2048],cut*8)
                assert anchor>=0,(cut,live.find(after[:2048]))
                pos=live.find(before[:2048],anchor-len(before)-4096,anchor-len(before)+6144)
                assert pos>=0 and pos%8==0,(pos,live.find(after[:2048]),cut)
                expected=before+after
                actual=live[pos:pos+len(expected)]
                if actual!=expected:
                    first=next(i for i,(a,b) in enumerate(zip(actual,expected)) if a!=b)//8
                    raise AssertionError((cut,first-8192,pos,anchor,(anchor-pos)//8,live.find(before[-2048:],pos)))
                print("Early trim matched 16384 stereo frames across cut",cut)
            if case=="--trim-bank":
                assert re.search(r'Shared verified prefix 8307[67] frames',log),log[-1800:]
                assert "Duration handoff" in log and f"latency 0 to {2048-block}" in log,log[-1800:]
            if case in ("--duration-bank","--shrink-bank"):
                assert any(int(n)>90000 for n in re.findall(r'Shared verified prefix (\d+) frames',log)),log[-1800:]
                assert "Duration handoff" in log and f"latency 0 to {2048-block}" in log,log[-1800:]
            if "--continuous-bank" in flags:
                if case in ("--wet-bank","--latency-bank","--falling-bank","--short-bank"):
                    assert "Armed shared replay gate" in log, log[-2400:]
                check="Verified staged trim during recording" if case=="--early-trim" else "Shared verified prefix"
                for needle in (check, "Continuous recording holds 0", "late 0"):
                    assert needle in log, log[-1200:]
                meter=re.search(r'meter (\d+) · stereo peaks',log)
                assert meter and 468<=int(meter[1])<=540,log[-1200:]
                print(*[line for line in log.splitlines() if 'handoff' in line or 'tail reports' in line or 'staged trim' in line or 'prefix' in line or 'holds' in line or 'late ' in line],sep='\n')
            query()
            assert observed, "shared playback group was never created"
            send('/g_queryTree',0,0)
            tree=wait('/g_queryTree.reply')
            assert tree.endswith(struct.pack('>iiiii',0,0,1,4567,0)),tree
            # pread keeps the server's shared output offset intact.
            size=os.fstat(console.fileno()).st_size
            report=os.pread(console.fileno(),size-checked,checked).decode(errors="replace")
            checked=size
            for line in report.splitlines():
                if any(token in line for token in ("FAILURE IN SERVER","ERROR:","late ")):
                    raise RuntimeError(f"{case} server log: {line}")
            print(case,'passed, second client intact and no residual playback group')
    finally:
        if server.poll() is None:
            send('/quit')
            try:
                server.wait(timeout=3)
            except subprocess.TimeoutExpired:
                server.terminate()
                server.wait(timeout=5)
        console.seek(0)
        server_log=console.read().decode(errors='replace')
        if sys.exc_info()[0] is None and ('FAILURE IN SERVER' in server_log or 'ERROR:' in server_log or 'late ' in server_log):
            raise RuntimeError(server_log[-1400:])
