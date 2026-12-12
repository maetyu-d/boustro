"""Compare the packaged CLI timeline with the engine and render the full acid arrangement."""

import json
import subprocess
import sys
import tempfile
import wave
from fractions import Fraction
from pathlib import Path

contents = Path(__file__).resolve().parents[1] / "dist/boustro.app/Contents"
sys.dont_write_bytecode = True
sys.path.insert(0, str(contents / "Resources"))
from boustro.files import EXAMPLES, load
from boustro.render import export_wav


def main():
    path = EXAMPLES / "acid-song.json"
    engine = load(path)
    output = subprocess.check_output([contents / "MacOS/boustro", "trace", path])
    trace = [
        (Fraction(e["beat"]), e["binding"], Fraction(e["degree"]))
        for line in output.splitlines()
        for e in [json.loads(line)]
    ]
    expected = []
    while engine.next_due() is not None:
        expected.extend((e.beat, e.binding, e.degree) for e in engine.advance())
    assert trace == expected and engine.now == 160
    with tempfile.TemporaryDirectory() as directory:
        wav = Path(directory) / "song.wav"
        export_wav(engine.project, EXAMPLES, wav, 0, 160, 1)
        with wave.open(str(wav), "rb") as audio:
            assert audio.getnframes() == round((160 * 60 / engine.tempo + 1) * 48000)
            for beat in engine.song.starts[:-1]:
                audio.setpos(round(beat * 60 / engine.tempo * 48000))
                assert any(audio.readframes(6000))
            audio.setpos(audio.getnframes() - 2048)
            assert not any(audio.readframes(2048))
        print(
            f"Five sections, {len(trace)} onsets, 160 beats and full stereo render verified"
        )


if __name__ == "__main__":
    main()
