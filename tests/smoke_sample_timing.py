"""Measure boustro score transitions by reading the samples scsynth actually wrote."""
from array import array
from fractions import Fraction as F
from pathlib import Path
import tempfile
import wave

from boustro.files import EXAMPLES, load
from boustro.render import export_wav
from boustro.server import BLOCK_SIZES

FIXTURES = Path(__file__).resolve().parent / "fixtures"
PROBE = dict(id="pulse", file=str(FIXTURES / "boustroTimingProbe.scsyndef"), synthDef="boustroTimingProbe",
             pitch=dict(mode="midi", control="freq"), policy="gated",
             gate=dict(control="gate", start=1, release=0), controls={}, defaults={})
PLAIN = dict(PROBE, file=str(FIXTURES / "boustroPlainLevel.scsyndef"), synthDef="boustroPlainLevel",
             controls={"gain": {"control": "level"}}, defaults={"gain": 0})


def render(root, binding, instructions, rate, block, start=0, end=1):
    cells = [dict(x=i, y=0, source=text) for i, text in enumerate(instructions)]
    project = dict(version=1, tempo=120, grid=dict(width=len(cells), height=1),
                   bindings=[binding], cells=cells)
    path = export_wav(project, EXAMPLES, root / "timing.wav", start, end, tail=0,
                      rate=rate, block_size=block)
    with wave.open(str(path)) as stream:
        assert stream.getframerate() == rate
        return array("h", stream.readframes(stream.getnframes()))[::2]


def check_edges(root, rate, block):
    # Place a four-stroke ratchet across a block boundary, with a 3-frame
    # gate and 2 silent frames per stroke. Neither edge is block aligned.
    beat = F(2, rate)
    start = 4093
    instructions = [f"wait({start*beat})", f"note(60, hits:4, step:{20*beat}, hold:{3*beat})",
                    "wait(2)"]
    samples = render(root, PROBE, instructions, rate, block)
    on = [i for i, value in enumerate(samples) if abs(value) > 1]
    expected = [start + stroke * 5 + i for stroke in range(4) for i in range(3)]
    assert on == expected, (rate, block, on[:24], expected)

    # A half-frame start and end round independently, across both tie directions.
    half = F(1, 2)
    samples = render(root, PROBE,
                     [f"wait({(start+half)*beat})", f"note(60, hold:{3*beat}, step:2)"],
                     rate, block)
    on = [i for i, value in enumerate(samples) if abs(value) > 1]
    assert on == list(range(round(start+half), round(start+3+half))), (rate, block, on[:12])

    samples = render(root, PROBE, [f"wait({start*beat})", f"note(60,hold:{beat/8},step:2)"],
                     rate, block)
    assert [i for i,v in enumerate(samples) if abs(v)>1] == [start]


def check_curved_flow(root, rate, block):
    cells = [r"flow(world.cell(3,0), \right, 2, curve:[3,1])", "wait(8)", "",
             "note(60,step:2,hits:4,hold:1/8)"]
    samples = render(root, PROBE, cells, rate, block, end=2)
    edges = [(i, value != 0) for i, value in enumerate(samples)
             if (value != 0) != (i > 0 and samples[i-1] != 0)]
    # The first written beat takes 3/2 performed beats. The second takes 1/2.
    frame = lambda beat: round(beat * rate / 2)
    expected = []
    for onset, duration in ((0, F(3,16)), (F(3,4), F(3,16)),
                            (F(3,2), F(1,16)), (F(7,4), F(1,16))):
        expected.extend([(frame(onset), True), (frame(onset+duration), False)])
    assert edges == expected, (rate, block, edges, expected)


def check_303(root, bank, rate):
    beat = F(2, rate)
    start = round(rate / 6) + 7
    for name in ("accent303", "slide303"):
        notes = [f"note(41, amp:0, step:{start*beat})",
                 f"note(48, hits:8, step:{8*beat}, amp:[0.8,0,0.8,0,0.8,0,0.8,0], "
                 "hit:[1,0,1,0,1,0,1,0], accent:[1,0,0,0,1,0,0,0], slide:0.03)",
                 "note(48, amp:0, step:2)"]
        samples = render(root, bank[name], notes, rate, 1)
        # Mean energy may vary with oscillator drift. Silent frames must separate every hit.
        on = [i for i, value in enumerate(samples) if value != 0]
        assert on == list(range(start, start + 8, 2)), (name, rate, on[:12])


def check_ramp(root, rate):
    binding = load(EXAMPLES / "first-steps.json").project["bindings"][0]
    beat = F(2, rate)
    start, length = 6157, 137
    def measure(action):
        cells = ["emit(0,amp:0.3,hold:1)", f"wait({start*beat})", action, "wait(2)"]
        return render(root, binding, cells, rate, 1)
    ref = measure("")
    fade = measure(rf"ramp(\amp,from:0.3,to:0,beats:{length*beat})")
    assert ref[:start+1] == fade[:start+1]
    errors = [abs(fade[i]/ref[i] - (1-(i-start)/length))
              for i in range(start, start+length) if abs(ref[i]) > 400]
    assert errors and max(errors) < 0.005
    assert not any(fade[start+length:])


def check_long_score(root, rate, block):
    # Crop a five-minute preroll; the calculated frame is relative to the original score.
    late = 600
    beat = F(2, rate)
    offset = 99
    samples = render(root, PROBE, [f"wait({late}+{offset*beat})", f"note(60,hold:{beat},step:2)"],
                     rate, block, start=late, end=late+1)
    on = [i for i, value in enumerate(samples) if abs(value) > 1]
    assert on == [offset], (rate, block, on[:10])


def check_plain_ramp(root, rate, synth):
    binding = dict(PLAIN, synthDef=synth, file=str(FIXTURES / (synth + ".scsyndef")))
    sample = F(2, rate)
    start = 4093
    # One held voice retargets between boustro control ticks. A second joins
    # the falling segment and holds its release level while the first continues.
    cells = ["emit(60,hold:2)", f"wait({start*sample})",
             rf"ramp(\gain,from:0,to:1/2,beats:{16*sample})", f"wait({8*sample})",
             rf"ramp(\gain,to:0,beats:{16*sample})", f"wait({4*sample})",
             f"emit(62,hold:{4*sample})", "wait(2)"]
    audio = render(root, binding, cells, rate, 1)
    expected = []
    for i in range(32):
        level = i * 1024 if i < 8 else max(0, (24-i) * 512)
        second = min(12, 24-i) * 512 if 12 <= i < 16 else 4096 if i >= 16 else 0
        expected.append(level + second)
    assert list(audio[start:start+32]) == expected, (rate, audio[start:start+32], expected)
    # Start and end round in opposite directions. The control must interpolate
    # across four output samples, even though the score span alone rounds to three.
    edge = start + F(3, 8)
    cells = ["emit(60,hold:2)", f"wait({edge*sample})",
             rf"ramp(\gain,from:0,to:1/2,beats:{F(27, 8)*sample})", "wait(2)"]
    audio = render(root, binding, cells, rate, 1)
    length = round(edge + F(27, 8)) - round(edge)
    for i in range(length+1):
        assert abs(audio[round(edge)+i] - round(16384*i/length)) <= 1


def main():
    bank = load(EXAMPLES / "acid-techno.json").bindings
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        for rate in (44100, 48000, 96000):
            for block in BLOCK_SIZES:
                check_edges(root, rate, block)
                check_curved_flow(root, rate, block)
                check_long_score(root, rate, block)
            check_303(root, bank, rate)
            check_ramp(root, rate)
            for synth in ("boustroPlainLevel", "boustroPlainAudio"):
                check_plain_ramp(root, rate, synth)
            print(f"{rate} Hz: flow, ratchet and gate edges, five-minute placement, 303 changes, "
                  "native and imported control ramps with retarget, join and release", flush=True)


if __name__ == "__main__":
    main()
