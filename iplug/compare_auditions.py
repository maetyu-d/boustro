"""Check native browser performances and render every stock voice offline."""
from collections import defaultdict
from math import isclose
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from boustro.core import Engine, mapped_pitch
from boustro.instruments import standard_banks
from boustro.voice_browser import Voice

app = 'dist/boustro Native.app/Contents/MacOS/boustro'
out = subprocess.check_output([app, '--check', '--test-voice-phrases'], text=True)
actual = defaultdict(list)
for line in out.splitlines():
    name, beat, degree, hold, hz, *params = line.split()
    values = dict(beat=beat, degree=degree, hold=hold, hz=hz)
    values.update(p.split('=', 1) for p in params)
    actual[name].append({k: float(v) for k, v in values.items()})

expected = defaultdict(list)
for family, bank in standard_banks(Path('examples')).items():
    for binding in bank.values():
        engine = Engine(Voice(family, binding, Path('examples')).score())
        while engine.next_due() is not None:
            for event in engine.advance():
                values = dict(event.controls)
                values.update(beat=event.beat, degree=event.degree, hold=event.hold,
                              hz=mapped_pitch(binding, event.degree, event.semitones))
                expected[binding['id']].append(values)
            assert not engine.heads[0].error, engine.heads[0].error
assert actual.keys() == expected.keys() and len(actual) == 42
for name, rows in expected.items():
    assert len(actual[name]) == len(rows), (name, len(rows), len(actual[name]))
    for i, (ref, got) in enumerate(zip(rows, actual[name])):
        assert ref.keys() == got.keys(), (name, ref.keys() ^ got.keys())
        for key in ref:
            assert isclose(float(ref[key]), got[key], rel_tol=1e-8, abs_tol=1e-8), (name,i,key,ref[key],got[key])
print(len(actual), 'audible voice phrases,', sum(map(len, actual.values())), 'notes matched')
