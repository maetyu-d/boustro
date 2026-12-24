"""Check two simultaneous private returns against their uninterrupted audio."""
from array import array
from pathlib import Path
import math, os, subprocess, tempfile

app = Path(__file__).resolve().parents[1] / "dist/boustro Native.app/Contents/MacOS/boustro"
with tempfile.TemporaryDirectory() as scratch:
    env = dict(os.environ, BOUSTRO_RECOVERY_TEST=scratch)
    env.pop("BOUSTRO_ISOLATED_TEST_PORT", None)
    mixes = []
    channels = []
    for mode in ("live", "cold"):
        print(mode, flush=True)
        args = [app, "--check", "--test-live", "--test-meter", "--chain-test",
                "--mix-test", "--whole-mix"]
        if mode == "cold":
            args.append("--recovery-test")
        r = subprocess.run([*args, "first-reverb"], env=env, capture_output=True, text=True, timeout=80)
        log = r.stdout + r.stderr
        if r.returncode or "overlapping tails 2" not in log or "late 0" not in log or "FAILURE IN SERVER" in log:
            raise SystemExit((r.returncode, log[-900:]))
        pair = [array("f", (Path(scratch) / f"{mode}-{i}.raw").read_bytes()) for i in range(2)]
        for x in pair:
            assert len(x)==96000 and all(map(math.isfinite,x)) and max(map(abs,x))>1e-6
        channels.append(pair)
        mixes.append(array("f", (a+b for a,b in zip(*pair))))
    for label,a,b in [("sum",*mixes),("first",channels[0][0],channels[1][0]),("second",channels[0][1],channels[1][1])]:
        print(label, "mismatched samples",sum(x!=y for x,y in zip(a,b)), "max error",max(abs(x-y) for x,y in zip(a,b)))
    assert mixes[0].tobytes()==mixes[1].tobytes()
    assert all(a.tobytes()==b.tobytes() for a,b in zip(*channels))
