from array import array
from fractions import Fraction as F
from pathlib import Path
import tempfile
import unittest
import wave

from boustro.core import Engine, PartGain, parse
from boustro.files import EXAMPLES, snapshot, write, load
from boustro.render import export_wav
from boustro.server import server_binary
from boustro.song import entry_instruction
from tests.test_boustro import engine


class PartLevel(unittest.TestCase):
    def test_retarget_snapshot_and_event_controls(self):
        e = engine(["gain(-12)", "gain(to: 0, beats: 2)", "note(2, amp:0.25, step:1)",
                    "gain(to:-9, beats:1/2)", "note(3, amp:0.125, step:1)", "stop()"])
        a, b, note = e.advance(audio=True)
        self.assertEqual((a.initial, b.target, dict(note.controls)["amp"]), (-12, 0, F(1,4)))
        c, note = e.advance(audio=True)
        self.assertEqual(c, PartGain(1, F(3,2), -6, -9, 0))
        self.assertEqual(dict(note.controls)["amp"], F(1,8))
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)/"state.json"
            write(path, snapshot(e))
            self.assertEqual(load(path).heads[0].gain, c)
        entry_instruction("gain(to: 0, beats: 8)")
        for bad in ("gain(to: 0, beats: 0)", "gain(1000)"):
            with self.assertRaises(ValueError):
                e.eval(parse(bad), e.heads[0])

    def test_ratchet_and_instrument_switch(self):
        project = engine(["gain(-6)", ">", "note(0, hits:3, step:1, amp:[0.1,0.3,0.2])",
                          "stop()"]).project
        project["bindings"].append(dict(project["bindings"][0], id="second"))
        project["cells"][1]["source"] = r"use(\second)"
        e = Engine(project)
        notes = []
        while e.next_due() is not None:
            notes.extend(n for n in e.advance(audio=True) if not isinstance(n, PartGain))
        self.assertFalse(e.heads[0].error)
        self.assertEqual([n.binding for n in notes], ["second"] * 3)
        self.assertEqual([dict(n.controls)["amp"] for n in notes], [F(1,10), F(3,10), F(1,5)])
        self.assertEqual(e.heads[0].gain.at(1), -6)

    @unittest.skipUnless(Path(server_binary()[0]).is_file(), "scsynth needed for rendered-audio comparison")
    def test_rendered_sustained_voice_and_other_part(self):
        def render(directory, name, command, first=True, second=True):
            e = engine(["emit(0, hold:3)", "rest(5)"],
                       ["emit(3, hold:3)", "rest(1)", command, "rest(4)"])
            e.add_head(0, 1, "right", "main", "glass", True)
            e.project["playheads"][0]["audible"] = second
            e.project["playheads"][1]["audible"] = first
            path = directory / (name+".wav")
            export_wav(e.project, EXAMPLES, path, 0, 3, 0, 48000)
            with wave.open(str(path)) as wav:
                return array("h", wav.readframes(wav.getnframes()))[::2]

        with tempfile.TemporaryDirectory() as d:
            directory = Path(d)
            a = render(directory, "lead", ">", second=False)
            b = render(directory, "bass", ">", first=False)
            mixed = render(directory, "mix", "gain(to:-12, beats:1)")
            self.assertGreater(max(a), 1000)
            self.assertGreater(max(b), 1000)
            for frame in (18000, 30000, 36000, 42000, 54000):
                db = -12 * max(0, min(1, (frame-24000)/24000))
                expected = a[frame] * 10**(db/20) + b[frame]
                self.assertAlmostEqual(mixed[frame], expected, delta=4)
