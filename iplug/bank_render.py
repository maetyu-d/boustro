"""Shared helpers for offline and live recording comparisons."""
from pathlib import Path
import math, struct, subprocess, tempfile, wave
from array import array

bundle = Path(__file__).resolve().parents[1] / 'dist/boustro Native.app/Contents'
sc = bundle / 'Helpers/boustroAudio.app/Contents'
defs = bundle / 'Resources'
rate, cut, frames = 48000, 48000, 192000

def string(s):
    b = s.encode() + bytes(1)
    return b + bytes(-len(b) % 4)

def msg(address, *args):
    types = ''.join({int:'i',str:'s',float:'f'}[type(a)] for a in args)
    return string(address)+string(','+types)+b''.join(
        string(a) if t=='s' else struct.pack('>'+t,a) for a,t in zip(args,types))

def synth(name, node, *args):
    return msg('/s_new','boustro'+name,node,1,0,*args)

def read(path):
    raw = path.read_bytes()
    pos = raw.index(b'data')
    size, = struct.unpack_from('<I',raw,pos+4)
    return raw[pos+8:pos+8+size]

def run(path, name, events):
    commands = path / (name+'.osc')
    result = path / (name+'.wav')
    with commands.open('wb') as stream:
        for frame, packets in events:
            body = b'#bundle\0'+struct.pack('>Q', round(frame*(1<<32)/rate))
            for packet in packets:
                body += struct.pack('>I',len(packet))+packet
            stream.write(struct.pack('>I',len(body))+body)
    r = subprocess.run([sc/'MacOS/scsynth','-U',sc/'Resources/plugins','-D','0',
        '-z','64','-o','2','-i','2','-N',commands,path/'input.wav',result,'48000','WAV','float'],
        text=True,capture_output=True,timeout=25)
    if r.returncode or 'FAILURE' in r.stdout+r.stderr or 'ERROR' in r.stdout+r.stderr:
        raise RuntimeError((r.returncode,r.stdout[-800:],r.stderr[-500:]))
    return read(result)


def verify_capture(work, reference, start, cut, count=304615):
    captured=(work/'take.raw.capture').read_bytes()
    assert len(captured)==count*8
    expected=reference[start*8:start*8+len(captured)]
    assert len(expected)==len(captured) and any(expected)
    assert start<cut<start+len(captured)//8
    if captured!=expected:
        errors=[i//2 for i,(x,y) in enumerate(zip(array('f',captured),array('f',expected))) if x!=y]
        a,b=array('f',captured),array('f',expected)
        print("Mismatched runs",[(i,a[2*i],b[2*i]) for j,i in enumerate(errors) if j==0 or i>errors[j-1]+1][:10])
        raise AssertionError(('capture mismatch',cut-start,len(errors),errors[:5],errors[-5:]))
    print("Matched complete capture",len(captured)//8,"stereo frames, split at",cut-start)
