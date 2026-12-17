"""Compare live vocoder edges to independent pulses on a private muted server."""
from array import array
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import wave

from boustro.core import Engine
from boustro.files import EXAMPLES
from boustro.server import Server, Transport, bundle, message
from tests.test_boustro import engine

FIXTURES = Path(__file__).parent / 'fixtures'


def check(block):
    p = engine(['note(0,step:1/7,hold:1)', '>', 'rest(1/7)', r'vocode(\off)',
                'rest(1/7)', '>', 'rest(1/7)', r'vocode(\off)', 'rest(2)'], ['rest(2)']).project
    p['playheads'].append(dict(p['playheads'][0], id=1, y=1))
    p['cells'][1]['source'] = r'vocode(\fft,source:1,size:2048)'
    p['cells'][5]['source'] = r'vocode(\classic,source:1,bands:64)'
    p['bindings'][0].update(synthDef='boustroTimingProbe', controls={}, defaults={'hold':1},
                            file=str((FIXTURES/'boustroTimingProbe.scsyndef').resolve()))
    e = Engine(p)
    s = Server(e.bindings, EXAMPLES, managed=True, block_size=block)
    try:
        for k in ('monitor','pilot'):
            s.send(message('/d_recv', (FIXTURES/(k+'.scsyndef')).read_bytes()))
            s.await_reply('/done','/d_recv')
        s.send(message('/b_alloc', 0, 2*s.server_rate, 2))
        s.await_reply('/done','/b_alloc')
        s.send(message('/s_new','monitor',s.allocate(),3,s.group))
        s.sync()
        t = Transport(e,s,lookahead=0.25)
        t.start()
        for k in range(5):
            stamp = t.origin + t.wall + t.score_seconds(Fraction(k,7))
            s.send(bundle(stamp, [message('/s_new','pilot',s.allocate(),0,0)]))
        while t.audible < 0.9:
            t.pump(until=1)
            time.sleep(0.003)
        s.poll()
        with TemporaryDirectory() as folder:
            path = Path(folder)/'live.wav'
            s.send(message('/b_write',0,str(path),'WAV','int16',-1,0,0))
            s.await_reply('/done','/b_write')
            with wave.open(str(path)) as f:
                pcm = array('h',f.readframes(f.getnframes()))
        audio = pcm[::2]
        refs = [i for i,v in enumerate(pcm[1::2]) if v>10000]
        assert len(refs)==5 and not t.late, (refs,t.late)
        for i,r in enumerate(refs):
            initial = 8192 if i%2 else 0
            edge = next(j for j in range(r-300,r+300) if abs(audio[j]-initial)>50)
            assert abs(edge-r)<=1, (block,edge,r)
        t.pause()
        print(f"{block} samples, five reference edges aligned, no late sends")
    finally:
        s.close()


if __name__ == '__main__':
    for block in (64,256):
        check(block)
