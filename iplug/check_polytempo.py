"""Check simultaneous 3:2 playback of the existing First Steps fixture."""
import json
import math
from pathlib import Path
import subprocess
import tempfile

doc = json.loads(Path("examples/first-steps.json").read_text())
doc["tempo"] = 120
doc["grid"]["height"] = 2
doc["sequences"].append(dict(doc["sequences"][0], id="fast", y=1))
doc["playheads"].append(dict(doc["playheads"][0], id=1, sequence="fast", y=1))
doc["cells"] += [dict(c, y=1) for c in doc["cells"]]
doc["regions"] = [dict(doc["sequences"][1], id="quick", clock={"bpm": 180})]
with tempfile.TemporaryDirectory() as tmp:
    path = Path(tmp).resolve() / "clockpair.json"
    path.write_text(json.dumps(doc))
    for mode in ([], ["--trace-stream"]):
        trace = subprocess.check_output([
            "dist/boustro Native.app/Contents/MacOS/boustro", "--check",
            "--trace-instruments", *mode, "--trace-files", str(path)
        ], text=True)
        for lane, rate in ((0, 1), (1, 1.5)):
            actual = [float(line.split()[2]) for line in trace.splitlines()
                      if line.startswith(f"clockpair {lane} ")]
            expected = [i/rate for i in range(int(32*rate)) if i%8 != 3]
            assert len(actual)==len(expected), (lane,actual)
            for a,b in zip(actual, expected):
                assert math.isclose(a,b,abs_tol=1e-7), (lane,a,b)
        print("3:2 matched 32 beats", mode or "offline")
