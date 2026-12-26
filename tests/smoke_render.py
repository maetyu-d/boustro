"""Render audio and compare the exact cropped samples against a full render."""

import tempfile
import wave
from array import array
from pathlib import Path
from fractions import Fraction as F
from boustro.render import export_wav
from boustro.files import EXAMPLES, load
from boustro.instruments import standard_banks


def samples(path):
    with wave.open(str(path), "rb") as w:
        assert (w.getnchannels(), w.getsampwidth(), w.getframerate()) == (2, 2, 48000)
        return w.readframes(w.getnframes())


def check_synth_timing(root):
    project = load(EXAMPLES / "first-steps.json").project
    project["tempo"] = 120

    def render(cells):
        project["grid"] = dict(width=len(cells), height=1)
        project["sequences"][0].update(project["grid"])
        project["cells"] = [dict(x=i,y=0,source=s) for i,s in enumerate(cells)]
        path = export_wav(project, EXAMPLES, root/"timing.wav", 0, 1, tail=0)
        return array("h", samples(path))[::2]

    shifts = [0, 1, 15, 31, 32, 63, 64]
    onsets = []
    for shift in shifts:
        x = render([f"wait({F(6144+shift,24000)})", "note(0,amp:0.3,step:1/8,hold:1/8)", "stop()"])
        onsets.append(next(i for i,v in enumerate(x) if abs(v)>32))
    assert [n-onsets[0] for n in onsets] == shifts, onsets

    # The entire 187.5-sample fade falls between consecutive boustro control ticks.
    start = 12288
    def held(action):
        return render(["emit(0,amp:0.3,hold:1)", f"wait({F(start,24000)})", action, "wait(1/8)", "stop()"])
    ref, fade = held(""), held(r"ramp(\amp,from:0.3,to:0,beats:1/128)")
    errors = [abs(fade[i] / ref[i] - max(0, 1 - (i-start)/187.5))
              for i in range(start, start+220) if abs(ref[i])>1000]
    assert errors and max(errors)<0.015, max(errors)
    print("48 kHz onset shifts:",shifts,"samples; maximum linear fade gain error:",round(max(errors),4))


def check_held_gain(root):
    banks = standard_banks(EXAMPLES)
    for family, name, voice_params in (("Galdr", "galdrFuneralOrgan", ",revMix:0,delayMix:0"),
                                       ("GutterSynth", "gutterBody", ",contact:1"),
                                       ("GutterSynth", "gutterSynth", "")):
        project = dict(version=1, tempo=120, grid=dict(width=4, height=1),
                       bindings=[banks[family][name]])

        def levels(action):
            instructions = [f"emit(55,hold:2,amp:0.25{voice_params})", "wait(1/2)", action, "wait(2)"]
            project["cells"] = [dict(x=i, y=0, source=c) for i, c in enumerate(instructions)]
            path = export_wav(project, EXAMPLES, root / "gain.wav", 0, 1, tail=0)
            return array("h", samples(path))

        # The gate stays open across the fade. The untreated voice is still sounding.
        ref = levels("")
        fade = levels(r"ramp(\amp,from:0.25,to:0,beats:1/8)")
        tail = slice(2*16000, 2*23000)
        assert max(map(abs, ref[tail])) > 15, name
        assert max(map(abs, fade[2*4000:2*11000])) > 15, name
        assert max(map(abs, fade[tail])) <= 1, name
        print(name, "held gain ramp verified")


def check_room_after_fade(root):
    """A faded Galdr note leaves its reverb to die away; gain silences both."""
    project = dict(version=1, tempo=120, grid=dict(width=4, height=1),
                   bindings=[standard_banks(EXAMPLES)["Galdr"]["galdrFuneralOrgan"]])

    def levels(action):
        instructions = ["emit(55,hold:8,amp:0.25)", "wait(1/2)", action, "wait(8)"]
        project["cells"] = [dict(x=i, y=0, source=c) for i, c in enumerate(instructions)]
        x = array("h", samples(export_wav(project, EXAMPLES, root / "room.wav", 0, 8, tail=0)))

        def rms(start, end):
            part = x[2 * round(start * 48000):2 * round(end * 48000)]
            return (sum(v * v for v in part) / len(part)) ** 0.5
        # Before the fade, just after it, then one, two and three seconds in.
        return [rms(*r) for r in ((0.1, 0.25), (0.33, 0.48), (1, 1.2), (2, 2.2), (3, 3.2))]

    note, *ringing = levels(r"ramp(\amp,from:0.25,to:0,beats:1/8)")
    assert note / 2 > ringing[0] > 32, (note, ringing)
    assert all(a > b * 1.4 for a, b in zip(ringing, ringing[1:])), ringing
    note, *silent = levels("gain(to:-90,beats:1/8)")
    assert note > 32 and max(silent) <= 1, (note, silent)
    print("Galdr reverb rings on after an amp fade and gain silences it")


def main():
    project = load(EXAMPLES / "overlap.json").project
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        check_synth_timing(root)
        check_held_gain(root)
        check_room_after_fade(root)
        full = root / "full.wav"
        clip = root / "clip.wav"
        export_wav(project, EXAMPLES, full, 0, 2, F(1, 4))
        export_wav(project, EXAMPLES, clip, 1, 2, F(1, 4))
        a, b = samples(full), samples(clip)
        beat_bytes = round(48000 * 60 / project["tempo"]) * 4
        assert b == a[beat_bytes :] and any(b[:2048])
        # The last chord sounds past the range end and then decays.
        assert len(b) > beat_bytes and any(b[beat_bytes :]) and not any(b[-4096:])
        print(
            f"Stereo PCM verified: {len(b) // 4} frames; exact range crop, overlapping voices and release tail"
        )


if __name__ == "__main__":
    main()
