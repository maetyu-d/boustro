"""Render all stock auditions through the packaged server and check each one."""

import sys
import tempfile
import wave
from array import array
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

resources = Path(__file__).resolve().parents[1] / "dist/boustro.app/Contents/Resources"
sys.dont_write_bytecode = True
sys.path.insert(0, str(resources))
from boustro.files import new_project, EXAMPLES
from boustro.render import export_wav
from boustro.voice_browser import voice_catalog


def check_contact_decay(voice, directory, block_size):
    """An impact must die away under an open gate, while friction keeps ringing."""
    with tempfile.TemporaryDirectory(dir=directory) as stage:
        for contact in (0, 1):
            score = voice.score("62")
            score["cells"][0]["source"] = f"note(62, step:4, hold:3, contact:{contact})"
            path = Path(stage) / f"contact-{contact}.wav"
            export_wav(score, voice.directory, path, 0, 4, block_size=block_size)
            with wave.open(str(path), "rb") as wav:
                def energy(start):
                    wav.setpos(start)
                    samples = array("h", wav.readframes(4800))
                    return sum(s * s for s in samples) / len(samples)
                attack, held = energy(0), energy(48000)
            assert attack > 100, (contact, attack)
            if contact == 0:
                assert held < attack * 0.01, (contact, attack, held)
            else:
                assert held > attack * 0.05, (contact, attack, held)


def main(directory, block_size=32):
    voices = [v for v in voice_catalog(new_project(), EXAMPLES) if v.family != "Project"]
    assert len(voices) == len({v.binding["id"] for v in voices}) == 42
    check_contact_decay(next(v for v in voices if v.binding["id"] == "gutterBody"), directory, block_size)
    def render(voice):
        name = voice.binding["id"]
        clip = directory / (name + ".wav")
        export_wav(voice.score(), voice.directory, clip, 0, 4, tail=1, block_size=block_size)
        with wave.open(str(clip), "rb") as wav:
            assert wav.getnframes() == 3 * 48000 and wav.getnchannels() == 2
            peak = max(map(abs, array("h", wav.readframes(wav.getnframes()))))
        assert 64 < peak < 32767, (name, peak)
        return clip, peak

    with ThreadPoolExecutor(max_workers=3) as pool:
        clips = []
        for clip, peak in pool.map(render, voices):
            print(clip.stem, peak)
            clips.append(clip)
    with tempfile.TemporaryDirectory(dir=directory) as stage:
        complete = Path(stage) / "boustro Voice Auditions.wav"
        with wave.open(str(complete), "wb") as reel:
            reel.setparams((2, 2, 48000, 0, "NONE", "not compressed"))
            for clip in clips:
                with wave.open(str(clip), "rb") as wav:
                    reel.writeframes(wav.readframes(wav.getnframes()))
        complete.replace(directory / complete.name)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        target = Path(sys.argv[1])
        target.mkdir(parents=True, exist_ok=True)
        main(target)
    else:
        with tempfile.TemporaryDirectory() as tmp:
            main(Path(tmp))
