"""Render each packaged acid voice and the complete grid without opening an audio device."""

import sys
import tempfile
import wave
from array import array
from pathlib import Path

resources = Path(__file__).resolve().parents[1] / "dist/boustro.app/Contents/Resources"
sys.dont_write_bytecode = True
sys.path.insert(0, str(resources))
from boustro.files import load
from boustro.instruments import controls
from boustro.render import export_wav


def main():
    folder = resources / "examples"
    engine = load(folder / "acid-techno.json")
    with tempfile.TemporaryDirectory() as tmp:
        for name in [*engine.bindings, "mix"]:
            score = dict(engine.project)
            if name != "mix":
                binding = engine.bindings[name]
                definition, params = controls(folder / binding["file"])
                assert definition == binding["synthDef"]
                assert binding["pitch"]["control"] in params
                assert all(
                    c.get("control", k) in params
                    for k, c in binding["controls"].items()
                )
                score["playheads"] = [
                    h for h in score["playheads"] if h["instrument"] == name
                ]
                if not score["playheads"]:
                    value = 4.09 if name == "cymbal808" else 40
                    score["playheads"] = [dict(engine.project["playheads"][0], instrument=name)]
                    score["cells"] = [dict(x=0, y=0, source=f"note({value},step:1)")]
            path = Path(tmp) / (name + ".wav")
            export_wav(score, folder, path, 0, 4, 1)
            with wave.open(str(path), "rb") as wav:
                assert wav.getnchannels() == 2
                samples = array("h", wav.readframes(wav.getnframes()))
            peak = max(map(abs, samples))
            assert 10 < peak < 32767, (name, peak)
            print(f"{name}: peak {peak}/32768")


if __name__ == "__main__":
    main()
