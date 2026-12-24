"""Run from the repository root after building both standalone apps."""
from fractions import Fraction
from pathlib import Path
import json
import subprocess
import sys
import math
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from boustro.core import mapped_pitch

catalog = json.loads(Path("iplug/catalog.json").read_text())
paths = [path for _, group in catalog for _, path, _ in group]
if len(set(paths)) != len(paths) or not paths:
    raise SystemExit("Expected distinct example paths")
native = subprocess.check_output(
    ["dist/boustro Native.app/Contents/MacOS/boustro", "--check", "--trace-instruments", *(["--trace-stream"] if "--rolling" in sys.argv else []), "--trace-files",
     *[str((Path("examples") / path).resolve()) for path in paths]], text=True
).splitlines()
for size in (1, 8, 16, 32, 64, 128, 256):
    block, offset = divmod(48000 * 600 + 17, size)
    tick = block * ((size << 32) // 48000) + ((offset << 32) // 48000) + 1
    if f"clock {size} {tick}" not in native:
        raise SystemExit(f"Clock mismatch at block size {size}")


def parse(line):
    _, lane, beat, degree, hold, shift, voice, pitch, *controls = line.split()
    return ((int(lane),voice), *[float(x) for x in (beat, degree, hold, shift)],
            tuple(sorted((k, float(v)) for k, v in
                         (pair.split("=") for pair in controls))),float(pitch))


def equivalent(left, right):
    return (left[0] == right[0]
            and all(abs(x-y) <= 1e-7 for x,y in zip(left[1:5],right[1:5]))
            and math.isclose(left[6],right[6],rel_tol=1e-8,abs_tol=1e-8)
            and len(left[5]) == len(right[5])
            and all(k == j and abs(x-y) <= 1e-7
                    for (k,x),(j,y) in zip(left[5],right[5])))


total = 0
for file in paths:
    document = json.loads((Path("examples") / file).read_text())
    timeline = document.get("song", {}).get("timeline", [])
    beats = sum(section["beats"] for section in timeline) or 32
    path = file.removesuffix(".json")
    name = path.split("/")[-1]
    raw = subprocess.check_output([
        "dist/boustro.app/Contents/MacOS/boustro", "trace",
        f"examples/{path}.json", "--beats", str(beats)
    ])
    bindings = {b["id"]: b for b in document["bindings"]}
    expected = sorted(
        ((event["lane"][0],event["binding"]), *[float(Fraction(event[key]))
                             for key in ("beat", "degree", "hold")],
         float(Fraction(event.get("semitones",0))),
         tuple(sorted((k, float(Fraction(v))) for k, v in event["controls"])),
         mapped_pitch(bindings[event["binding"]],Fraction(event["degree"]),Fraction(event.get("semitones",0))))
        for event in map(json.loads, raw.splitlines())
    )
    actual = sorted(parse(line)
                    for line in native if line.startswith(name + " "))
    if not expected or len(expected) != len(actual) or not all(map(equivalent,expected,actual)):
        print(next(((a,b) for a,b in zip(expected,actual) if not equivalent(a,b)),None))
        raise SystemExit(f"{name} differs: {len(expected)} reference, {len(actual)} native")
    print(f"{name} matched {len(actual)} events")
    total += len(actual)
print(f"{len(paths)} scores matched, {total} events")
