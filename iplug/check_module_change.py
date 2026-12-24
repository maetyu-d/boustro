"""Exercise private recovery with a mismatched bundled UGen fingerprint."""
from pathlib import Path
import json,os,subprocess,sys

def reject_change(folder):
    path=folder/"performance.json"
    original=path.read_bytes()
    doc=json.loads(original)
    assert "ImportedTank.scx" in doc["dspState1"]["modules1"]
    doc["dspState1"]["modules1"]["ImportedTank.scx"]="different"
    try:
        path.write_text(json.dumps(doc))
        result=subprocess.run([folder/"Test.app/Contents/MacOS/boustro","--check","--test-live",
            "--test-meter","--mix-test","--room-state","--recovery-test","first-reverb"],
            env=dict(os.environ,BOUSTRO_RECOVERY_TEST=str(folder)),capture_output=True,text=True,timeout=60)
        log=result.stdout+result.stderr
        assert result.returncode and "Bundled plug-ins changed" in log,(result.returncode,log[-600:])
        print("Changed module fingerprint rejected")
    finally:
        path.write_bytes(original)

if __name__=="__main__":
    reject_change(Path(sys.argv[1]))
