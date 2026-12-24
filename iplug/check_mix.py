"""Compare float32 stereo output at the same score frames after private recovery."""
from pathlib import Path
from tempfile import TemporaryDirectory
from array import array
import base64, hashlib, json, math, os, re, subprocess, sys

root=Path(__file__).resolve().parents[1]
binary=root/"dist/boustro Native.app/Contents/MacOS/boustro"
def render(path, flags):
    result=subprocess.run([binary,"--check","--test-live","--test-meter","--mix-test",*flags,"first-reverb"],
                          env=dict(os.environ,BOUSTRO_RECOVERY_TEST=str(path)),timeout=80,
                          text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
    if result.returncode or "FAILURE IN SERVER" in result.stdout:
        print(result.stdout[-1400:])
        raise SystemExit(f"{flags}: {result.returncode}")
    return result.stdout

def compare(path, name, frame, block):
    ref=(path/"reference.raw").read_bytes()
    got=(path/f"{name}.raw").read_bytes()
    # Start at the first sample of the reveal block. No signal-dependent alignment.
    first=((frame+block-1)//block)*block
    stop=first+48000
    assert min(len(ref),len(got))>=8*stop
    a=ref[first*8:stop*8]; b=got[first*8:stop*8]
    x=array("f",a); y=array("f",b)
    for data in [x,y]:
        assert all(map(math.isfinite,data))
        assert min(max(map(abs,data[c::2])) for c in (0,1))>1e-7
    mismatches=sum(a[i:i+8]!=b[i:i+8] for i in range(0,len(a),8))
    print(f"{name} at {first}: {mismatches}/48000 unequal stereo frames, max error {max(abs(u-v) for u,v in zip(x,y)):.9g}")
    return a==b

def check(path,case):
    flag="--"+("room" if case in ("import","external") else case)+"-state"
    if case in ("import","external"):
        data=(root/"examples/synthdefs/effects/boustroSharedRoom.scsyndef").read_bytes()
        assert data[11:11+data[10]]==b"boustroSharedRoom"
        imported=data[:10]+b"\x08testRoom"+data[11+data[10]:]
        if case=="external":
            assert imported.count(b"\x09FreeVerb2")==1
            imported=imported.replace(b"\x09FreeVerb2",b"\x0cImportedTank")
        (path/"testRoom.scsyndef").write_bytes(imported)
    render(path,[flag,"--crash-test","--reference"])
    log=render(path,[flag,"--crash-test"])
    saved=json.loads((path/"performance.json").read_text())
    if case in ("import","external"):
        if case=="external":
            import struct
            histories=[base64.b64decode(x) for x in saved["dspState1"]["large1"]]
            assert any(struct.unpack_from("=6i",x)[2]==17 and len(x)==24+8202*4 for x in histories)
        digest=base64.b64encode(hashlib.sha256(imported).digest()).decode()
        assert saved["dspState1"]["imports1"]["testRoom"]==digest
    cold=render(path,[flag,"--recovery-test"])
    print(case,flush=True)
    results=[]
    for label,text in [("Server",log),("Disk",cold)]:
        match=re.search(label+r" recovered at frame (\d+) .*late 0",text)
        assert match
        frame=int(match[1])
        if label=="Disk": assert frame==saved["frame"]
        block=saved["playBlock"]
        latency=2048-block if case=="fft" else 0
        results.append(compare(path,label.lower(),frame+latency,block))
    return all(results)

if __name__=="__main__":
    ok=True
    for case in sys.argv[1:] or ["import"]:
        with TemporaryDirectory() as folder:
            ok &= check(Path(folder),case)
    sys.exit(0 if ok else 1)
