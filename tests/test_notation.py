import unittest

from boustro.notation import notation, pitch_colours, WHEEL
from boustro.syntax import parse


class GridNotation(unittest.TestCase):
    def test_switchback_fit_labels(self):
        note = notation(parse("note(38, step:1/2, accent:1)"))
        self.assertEqual(note[:3], ("♪ 38", "½ beat · accent 1", (38,)))
        self.assertEqual(notation(parse("rest(1/4)"))[0], "rest ¼")
        self.assertEqual(notation(parse(r"branch(t % 32 < 16, \left, \down)"))[0], "← ↓")
        self.assertEqual(notation(parse("^"))[0], "↑")

    def test_jumps_and_flows_without_a_length(self):
        self.assertEqual(notation(parse("jump(fill)"))[:2], ("Jump", "fill"))
        self.assertEqual(notation(parse(r"jump(fill, \down)"))[:2], ("Jump ↓", "fill"))
        self.assertEqual(notation(parse("flow(fill)"))[:2], ("Flow →", "once · fill"))

    def test_pitch_wheel_for_notes_chords_and_raw_controls(self):
        midi = {"pitch": {"mode": "midi"}}
        chord = notation(parse("note([60, 64, 67])"))
        self.assertEqual(pitch_colours(chord[2], midi), ("#ff0000", "#c3f2ff", "#ff7f00"))
        self.assertEqual(pitch_colours(range(60, 72), midi), WHEEL)
        self.assertEqual(pitch_colours([440], {"pitch": {"mode": "frequency"}}), (WHEEL[9],))
        self.assertEqual(pitch_colours([6500], {"pitch": {"mode": "raw"}}), ())
        self.assertEqual(pitch_colours(notation(parse("note(t)"))[2], midi), ())
