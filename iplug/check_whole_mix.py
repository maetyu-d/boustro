"""Compare complete private stereo renders, including crash boundary and tail."""
from check_mix import binary
from pathlib import Path
from tempfile import TemporaryDirectory
from array import array
import hashlib, json, math, os, re, subprocess, sys

def check(path, case, when):
    flags = {"echo":["--echo-state"],"external":["--room-state"]}.get(case,[])
    score = "first-reverb" if flags else case
    duplicate=case=="duplicate-grid-history"
    if duplicate: case="structural-grid-history"
    structural=case.startswith("structural-")
    if structural: case=case[len("structural-"):]
    history=case in ("history","grid-history")
    if case=="grid-history":
        flags=["--grid-history-test"]
        score="first-steps"
    if case=="history":
        flags=["--history-test"]
        score="study-02-late-train"
    handoff=case=="handoff"
    if handoff:
        flags=["--grid-history-test","--handoff-mix"]
        score="first-reverb"
        when=6.65
    if duplicate: flags.append("--duplicate-history")
    if structural: flags.append("--structural-history")
    if case=="external":
        from processor_fixture import mixed_graph
        source=path/"testRoom.scsyndef"
        source.write_bytes(mixed_graph(source.read_bytes()))
    def run(*args):
        result=subprocess.run([binary,"--check","--test-live","--test-meter","--mix-test",
            "--whole-mix",*flags,*args,score],env=dict(os.environ,BOUSTRO_RECOVERY_TEST=str(path),
            BOUSTRO_CRASH_AT=str(when)),capture_output=True,text=True,timeout=75 if history else 1500)
        log=result.stdout+result.stderr
        if result.returncode or "FAILURE IN SERVER" in log:
            raise RuntimeError((args,result.returncode,log[-1400:]))
        return log
    origin=0
    if handoff:
        server=run("--crash-test")
        checkpoint=(path/"performance.json").read_bytes()
        snapshot=json.loads(checkpoint)
        origin=snapshot["serverStart"]
        assert 0<origin<snapshot["frame"] and snapshot["project"]["effects"][0]["synthDef"]=="boustroEcho"
        assert origin<6*48000<snapshot["frame"],(origin,snapshot["frame"])
        print("Replacement starts",origin,flush=True)
        run("--recovery-test","--reference")
        (path/"performance.json").write_bytes(checkpoint)
    elif history:
        # Let live scheduling select both boundaries, then replay those exact
        # authored revisions uninterrupted from frame zero as the reference.
        server=run("--crash-test")
        checkpoint=(path/"performance.json").read_bytes()
        snapshot=json.loads(checkpoint)
        versions=snapshot["windows"]
        cuts=[v["untilFrame"] for v in versions]
        assert cuts==sorted(set(cuts)) and 0<cuts[0]<=cuts[-1]<=snapshot["frame"]
        assert versions[0]["cells"]!=versions[1]["cells"]
        if duplicate: assert versions[-1]["rebuildGraph"]
        if structural:
            assert versions[-1]["playheads"]!=snapshot["project"]["playheads"]
        if case=="grid-history":
            assert [v["until"] for v in versions]==[0,0,8]
        elif not structural:
            assert len(cuts)==2 and versions[1]["song"]!=snapshot["project"]["song"]
        print("Edit frames",cuts,flush=True)
        run("--recovery-test","--reference")
        (path/"performance.json").write_bytes(checkpoint)
    else:
        run("--crash-test","--reference")
    reference=(path/"reference.raw").read_bytes()
    print(case,"reference",len(reference)//8,hashlib.sha256(reference).hexdigest(),flush=True)
    if not history and not handoff:
        (path/"performance.json").unlink(missing_ok=True)
        server=run("--crash-test")
    print(case,'server restarted',flush=True)
    prefix=(path/"prefix.raw").read_bytes()
    saved=json.loads((path/"performance.json").read_text())
    if case=="external":
        import base64,struct
        state=saved["dspState1"]
        assert state["modules1"]["ImportedTank.scx"]==base64.b64encode(
            hashlib.sha256((path/"Test.app/Contents/Helpers/boustroAudio.app/Contents/Resources/plugins/ImportedTank.scx").read_bytes()).digest()).decode()
        records=[base64.b64decode(x) for x in state["large1"]]
        missing=set(range(34,50))-{struct.unpack_from("=6i",x)[2] for x in records}
        assert not missing,missing
        degrade=[struct.unpack_from("=6i",x) for x in records if struct.unpack_from("=6i",x)[2]==33]
        assert len({key[1] for key in degrade if key[5]==26})==2,degrade
        assert any(struct.unpack_from("=6i",x)[2]==17 and len(x)==24+8202*4
                   and struct.unpack_from("=f",x,24)[0]==2 for x in records)
    doc=saved["project"]
    if handoff or case=="grid-history":
        total=480000
    else:
        beats=sum(float(s["beats"]) for s in doc["song"]["timeline"])
        total=round(beats*2880000/float(doc["tempo"]))+48000
    assert len(reference)==total*8,(total,len(reference)//8)
    samples=array("f",reference)
    assert all(map(math.isfinite,samples))
    assert all(max(map(abs,samples[i::2]))>1e-6 for i in (0,1))
    assert 0<(saved["frame"]-origin)*8<=len(prefix)<len(reference)
    for label in ("Server","Disk"):
        log=server if label=="Server" else run("--recovery-test")
        if case=="external":
            assert "All mixed processor histories restored" in log,log[-600:]
        frame=int(re.search(label+r" recovered at frame (\d+) .*late 0",log)[1])
        frame-=origin
        if label=="Server":
            assert 0<=len(prefix)//8-frame<=saved["playBlock"],(frame,len(prefix)//8)
        else:
            assert frame==saved["frame"]-origin
        block=saved["playBlock"]
        cut=((frame+block-1)//block)*block*8
        audio=(path/(label.lower()+".raw")).read_bytes()
        assert len(audio)==len(reference) and cut<=len(prefix),(len(audio),cut,len(prefix))
        assert not any(array("f",audio[:cut])), "audible warmup"
        joined=prefix[:cut]+audio[cut:]
        if joined!=reference:
            first=last=None
            count=0
            for i in range(total):
                if joined[i*8:i*8+8]!=reference[i*8:i*8+8]:
                    if first is None: first=i
                    last=i
                    count+=1
            raise AssertionError((label,frame,count,first,last))
        print(label,frame,"identical",total,"stereo frames",flush=True)
    if handoff:
        wet=(path/"live-wet.raw").read_bytes()
        cold=(path/"cold-wet.raw").read_bytes()
        block=snapshot["wetHistory"]["block"]
        start=(snapshot["frame"]+block-1)//block*block
        assert len(wet)==len(cold)==480000*8
        earliest=next((i//2 for i,x in enumerate(array("f",cold)) if x!=0),None)
        print("Wet checkpoint",start,"first nonzero",earliest,flush=True)
        print("Wet peak",max(map(abs,array("f",cold[:start*8]))),"suffix equal",wet[start*8:]==cold[start*8:],flush=True)
        assert earliest is not None and earliest>=start, "unexpected wet reveal"
        assert max(map(abs,array("f",wet[start*8:])))>1e-5
        if wet[start*8:]!=cold[start*8:]:
            first=next(i for i in range(start,480000) if wet[i*8:i*8+8]!=cold[i*8:i*8+8])
            raise AssertionError(("wet tail mismatch",start,first))
        print("Cold hall identical",480000-start,"stereo frames",flush=True)

if __name__=="__main__":
    for case in sys.argv[1:] or ["echo","study-02-late-train"]:
        with TemporaryDirectory() as folder:
            check(Path(folder),case,float(os.getenv("BOUSTRO_CRASH_AT","6.1")))
