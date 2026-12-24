"""Restart only our isolated scsynth. Reuse the previous client's IDs."""
from bank_render import bundle,sc,msg
import sys,re,os,signal,socket,struct,subprocess,tempfile,time
from contextlib import contextmanager

delayed="--delayed" in sys.argv
resize="--resize-bank" in sys.argv
cross='--cross-take' in sys.argv
worker='--delay-checkpoint-ack' in sys.argv
pending='--delay-edit-ack' in sys.argv
after_edit=worker or pending or cross or resize or "--after-edit" in sys.argv
cut=None
sock=socket.socket(socket.AF_INET,socket.SOCK_DGRAM)
with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as probe:
    probe.bind(('127.0.0.1',0))
    addr=probe.getsockname()
sock.connect(addr)
sock.settimeout(.15)

def receive(name,timeout=3):
    until=time.monotonic()+timeout
    while time.monotonic()<until:
        try: data=sock.recv(8192)
        except socket.timeout:continue
        if data.startswith(name.encode()+bytes(1)):return data
        if data.startswith(b'/fail'):raise RuntimeError(data)
    raise TimeoutError(name)

def request(name,reply,*args):
    sock.send(msg(name,*args))
    return receive(reply)

@contextmanager
def isolated():
    args=[sc/'MacOS/scsynth','-u',str(addr[1]),'-B',addr[0],'-i','0','-o','2','-D','0',
          '-a','4096','-c','16384','-m','262144','-b','4096','-w','256','-z','64','-U',sc/'Resources/plugins']
    with tempfile.TemporaryFile() as log, subprocess.Popen(args,stdout=log,stderr=subprocess.STDOUT,
            env=dict(os.environ,BOUSTRO_RECOVERY_TEST='isolated')) as host:
        try:
            for _ in range(40):
                assert host.poll() is None
                try:
                    sock.send(msg('/status'))
                    receive('/status.reply',.2)
                    break
                except (TimeoutError,ConnectionRefusedError):time.sleep(.05)
            else:raise TimeoutError('boot')
            result=request('/notify','/done',1)
            host.test_client,count=struct.unpack('>ii',result[-8:])
            assert count==64 and host.test_client in ((0,1) if delayed else (0,))
            yield host
        finally:
            if host.poll() is None:host.terminate()
            try:host.wait(timeout=3)
            except subprocess.TimeoutExpired:host.kill()

with tempfile.TemporaryFile() as log:
    app=None
    try:
        with isolated() as server:
            app=subprocess.Popen([bundle/'MacOS/boustro','--check','--test-live','--test-meter',
                '--switch-test','--continuous-bank','--shared-restart',*(['--resize-bank'] if resize else []),*(['--cross-take'] if cross else []),*(['--delay-edit-ack'] if pending else []),*(['--delay-checkpoint-ack'] if worker else []),'first-steps'],
                env=dict(os.environ,BOUSTRO_ISOLATED_TEST_PORT=str(addr[1])),stdout=log,stderr=subprocess.STDOUT)
            until=time.monotonic()+16
            while time.monotonic()<until:
                meter=receive('/boustroMeter',6)
                base=struct.unpack_from('>I',meter,24)[0]>>26<<26
                if base==2<<26:break
            else:raise TimeoutError('no replacement client')
            # Kill the host only after a verified checkpoint within the
            # second seven-beat writer. Never depend on process startup time.
            until=time.monotonic()+18
            while time.monotonic()<until:
                lines=os.pread(log.fileno(),65536,0)
                positions=re.findall(rb'Shared checkpoint (\d+)',lines)
                if after_edit:
                    label=b'pending' if worker else b'cut'
                    marker=re.search(rb'Shared '+label+rb' checkpoint (\d+) .*?(\d+) slots',lines)
                    if marker:
                        if 'BOUSTRO_TEST_DENY_CUT_WRITE' in os.environ:
                            assert lines.count(b'Reading shared cut via OSC')==1,lines[-1200:]
                        cut=int(marker[1])
                        assert int(marker[2])==(8 if resize else 4)
                        assert b'cut '+str(cut).encode() in lines
                        assert (b'latency 0 to 0' if resize else b'latency 0 to 1984') in lines
                        base=1<<26
                        break
                elif positions and 230000<int(positions[-1])<365000:break
                time.sleep(.02)
            else:raise AssertionError(lines[-5000:])
            if not delayed:app.send_signal(signal.SIGSTOP)
            server.kill()
        if delayed:time.sleep(2)
        with isolated() as replacement:
            clients=[]
            for number in (() if delayed else (1,2)):
                other=socket.socket(socket.AF_INET,socket.SOCK_DGRAM)
                other.settimeout(2)
                other.connect(addr)
                other.send(msg('/notify',1))
                assert other.recv(1024).endswith(struct.pack('>ii',number,64))
                clients.append(other)
            if delayed:base=replacement.test_client<<26
            root=base+896
            for group in (root,base+640):
                request('/g_new','/n_go',group,1,0)
            request('/d_load','/done',str(bundle/'Resources/boustroPhaseOwner.scsyndef'))
            request('/s_new','/n_go','boustroPhaseOwner',base+995,0,base+640,'token',0.)
            slot=(base>>26)*64
            request('/b_alloc','/done',slot,8,2)
            sock.send(msg('/b_set',slot,0,.375))
            if not delayed:app.send_signal(signal.SIGCONT)
            code=app.wait(timeout=40)
            log.seek(0)
            lines=log.read().decode(errors='replace')
            print(lines[-1250:])
            assert "Late dispatch frame" not in lines,lines[-1800:]
            if 'BOUSTRO_TEST_DENY_BANK_READ' in os.environ:
                assert lines.count('Shared bank read rejected, retrying via OSC')==1,lines[-1500:]
            assert code==0 and 'Shared recovery resumed' in lines and 'restored buffers byte for byte' in lines and 'Verified continued shared take' in lines,code
            if worker:
                assert f'Accepted verified cut at server loss {cut}' in lines,lines[-1800:]
                assert 'Shared cut checkpoint' not in lines
            if pending:
                assert lines.count('before UI acknowledgement')==1,lines[-1800:]
            if cross:assert "48000 new frames across 2 takes" in lines,lines[-1400:]
            if after_edit:
                assert f'Shared recovery resumed at {cut} ' in lines
                print('Recovered exact edit boundary',cut)
            for node in (root,base+640,base+995):
                info=request('/n_query','/n_info',node)
                offset=(info.index(bytes(1),8)+4)&~3
                assert struct.unpack_from('>I',info,offset)[0]==node,info
            assert request('/b_get','/b_set',slot,0).endswith(struct.pack('>f',.375))
            print('Delayed restart, second client intact' if delayed else
                  'Restart detected. Reused node IDs and recording buffer survived.')
            for other in clients:other.close()
    finally:
        if app and app.poll() is None:
            app.send_signal(signal.SIGCONT)
            app.kill()
            app.wait()
