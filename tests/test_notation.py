import unittest

from boustro.core import Engine
from boustro.graphics.cells import describe
from boustro.notation import VARIES, notation, pitch_colours, row_scales, WHEEL
from boustro.starters import STARTERS
from boustro.syntax import parse


class GridNotation(unittest.TestCase):
    def test_notes_in_a_scale_are_named_as_they_sound(self):
        engine = STARTERS[2].build()
        parts = engine.project["playheads"]
        scales = row_scales(engine)
        def caption(x, y):
            return describe(engine, (x, y), engine.grid[x, y], [parts[y]], scales.get(y))["caption"]
        self.assertEqual([caption(x, 1) for x in range(1, 5)], ["C2", "A1", "F2", "G1"])
        self.assertEqual(caption(1, 3), "D3")  # The snare follows no harmony.
        heard = []
        while engine.next_due() < 16:
            heard += [e.degree for e in engine.advance() if getattr(e, "binding", "") == "fmBass"]
        self.assertEqual(heard, [36, 33, 41, 31])

    def test_notes_have_no_fixed_name_while_the_key_changes(self):
        project = STARTERS[2].build().project
        project["cells"].append(dict(x=6, y=0, source=r"harmony(\song, D4, \major)"))
        self.assertEqual(row_scales(Engine(project)), {0: VARIES, 1: VARIES})
        project["cells"][-1]["source"] = r"followHarmony(\off)"
        self.assertEqual(row_scales(Engine(project)), {0: VARIES, 1: (60, "major")})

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
