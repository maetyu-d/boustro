"""Render the three source-archive SH-101 voices through the packaged server in isolation, in sequence."""

import json
import sys
import tempfile
import wave
from array import array
from pathlib import Path

resources = Path(__file__).resolve().parents[1] / "dist/boustro.app/Contents/Resources"
sys.dont_write_bytecode = True
sys.path.insert(0, str(resources))
from boustro.instruments import controls
EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
from boustro.render import export_wav


def main(output):
    bank = json.loads((EXAMPLES / "synthdefs/sh101/bindings.json").read_text())
    phrases = {
        "sh101Sub": ["note(36, hold:2, step:1)", "note(43, strike:0, glide:0.16, step:2)",
                     "note(39, step:1/2)", "note(46, step:1/2)", "note(36, step:2, hold:1)",
                     "note(41, step:2, hold:1/2)"],
        "sh101PWM": ["note(60, hold:2, step:2)", "note(67, hold:2, step:2)",
                     "note(70, hold:1, step:1)", "note(65, hold:2, step:3)"],
        "sh101Pluck": ["note(48, hits:2, step:1, hold:1/4)", "note(55, step:1)",
                       "note(62, hits:3, step:1, hold:1/8)", "rest(1)",
                       "note(60, step:1)", "note(55, hits:2, step:1)", "note(48, step:2)"],
    }
    heads, cells, scenes, timeline = [], [], {}, []
    for row, binding in enumerate(bank):
        voice = binding["id"]
        name, params = controls(EXAMPLES / binding["file"])
        assert name == binding["synthDef"]
        assert all(meta.get("control", k) in params for k, meta in binding["controls"].items())
        heads.append(dict(id=row, x=0, y=row, direction="right", sequence="main", instrument=voice))
        cells.extend(dict(x=x, y=row, source=s) for x, s in enumerate(phrases[voice]))
        scenes[voice] = [row]
        timeline.append(dict(scene=voice, beats=8))
    score = dict(version=1, tempo=120, grid=dict(width=8, height=3), cells=cells,
                 playheads=heads, bindings=bank, song=dict(beatsPerBar=4, scenes=scenes, timeline=timeline))
    export_wav(score, EXAMPLES, output, 0, 24, 1)
    with wave.open(str(output)) as wav:
        rate = wav.getframerate()
        assert wav.getnchannels() == 2 and rate == 48000
        def peak(start, length):
            wav.setpos(round(start * rate))
            return max(map(abs, array("h", wav.readframes(round(length * rate)))))
        for i, binding in enumerate(bank):
            level = peak(i * 4, 4)
            assert 64 < level < 32767, (binding["id"], level)
            print(binding["id"], level)
        assert peak(0.72, 0.12) > 64  # The pitch change under strike:0 is audible.
        assert peak(1.25, 0.15) < 8   # The tied note respects the first strike's hold.
        assert peak(12.8, 0.1) < 8    # Release tail is silent.


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        main(Path(sys.argv[1]) if len(sys.argv) > 1 else Path(tmp) / "sh101.wav")
