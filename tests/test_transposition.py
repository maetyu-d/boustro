import tempfile
import unittest
from fractions import Fraction as F
from pathlib import Path

from tests.test_boustro import engine
from boustro.core import Engine
from boustro.files import captured_project, load, snapshot, write
from boustro.flow_view import preview_launch
from boustro.notation import notation, pitch_colours, written_interval
from boustro.render import Score
from boustro.server import decode
from boustro.song import entry_instruction
from boustro.syntax import parse, source


class CellTransposition(unittest.TestCase):
    def finish(self, score):
        events = []
        while score.next_due() is not None:
            self.assertLessEqual(score.next_due(), 8)
            events.extend(score.advance())
            for head in score.heads.values():
                self.assertFalse(head.error, head.error)
        return events

    def test_chromatic_interval_after_each_pitch_mapping(self):
        for mapping, degree, hz in (
            (dict(mode="midi"), 69, 440),
            (dict(mode="frequency"), 220, 220),
            (dict(mode="ratio", rootHz=300), F(3,2), 450),
            (dict(mode="table", rootHz=300, ratios=[1,1.25,1.5]), 1, 375),
            (dict(mode="scaleDegree", rootHz=300, ratios=[1,1.25,1.5]), -1, 225),
            (dict(mode="nTet", rootHz=220, divisions=19), 19, 440),
            (dict(mode="raw"), 2, 2), (dict(mode="variant"), 3, 3),
        ):
            with self.subTest(mode=mapping["mode"]):
                project = engine(["stop()"]).project
                project["bindings"][0]["pitch"] = dict(mapping, control="freq")
                project["cells"][0]["source"] = f"transpose(-7/2, {{ note({degree}) }})"
                score = Engine(project)
                renderer = Score(score)
                event, = score.advance()
                packet, = renderer.commands(0, [event])
                _, args = decode(packet)
                controls = dict(zip(args[4::2], args[5::2]))
                pitched = mapping["mode"] not in ("raw", "variant")
                self.assertEqual((event.degree, event.semitones), (degree, F(-7,2) if pitched else 0))
                self.assertAlmostEqual(controls["freq"], hz * (2**(-3.5/12) if pitched else 1), places=4)

    def test_addressed_edits_compose_and_preserve_the_readers_expression(self):
        score = engine(
            ["target = world.cell(0,1)", "interval = 7", "target.transpose(semitones: interval)",
             "target.transpose(-12)", "stop()"],
            ["note([melody, melody+2], step:1/2)", "stop()"],
        ).project
        score["playheads"].append(dict(score["playheads"][0], id=1, y=1))
        e = Engine(score)
        e.heads[1].locals["melody"] = 4
        events = self.finish(e)
        self.assertEqual([(v.degree, v.semitones) for v in events], [(4,-5), (6,-5)])
        h = e.heads[0]
        target = e.grid[0,1]
        self.assertEqual(target.op, "transpose")
        self.assertIn("melody", source(target))
        h.locals["p"] = h.locals["target"]
        self.assertEqual(e.eval(parse(r"p.get(\degree)"), h), parse("[melody, melody+2]"))
        e.eval(parse(r"p.set(\degree, 5)"), h)
        self.assertEqual(written_interval(e.grid[0,1]), -5)
        e.eval(parse("p.transpose(5)"), h)
        self.assertEqual(e.grid[0,1].op, "call")

    def test_ratchets_capture_replay_snapshot_and_phrase_export(self):
        score = engine(["n = 12", "transpose(n, { note([0,2], step:1, hits:2, hold:1/3) })",
                        "riff = capture(main, start:0, end:1, column:1)",
                        "transpose(-7, {play(riff)})", "emit(1)", "stop()"])
        first = score.advance()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "pending.json"
            write(path, snapshot(score))
            restored = load(path)
        tail = self.finish(score)
        self.assertEqual(tail, self.finish(restored))
        self.assertEqual([(e.beat, e.degree, e.semitones, e.hold) for e in first + tail],
                         [(beat, degree, shift, F(1,3))
                          for beat, shift in [(0,12),(F(1,2),12),(1,5),(F(3,2),5)]
                          for degree in (0,2)] + [(2,1,0,F(1,4))])
        exported = Engine(captured_project(score, score.heads[0].locals["riff"]))
        self.assertEqual([e.semitones for e in exported.advance()], [12,12])

    def test_nested_flow_and_arrangement_handoff(self):
        e = engine([r"transpose(12, {flow(cell(0,1), \right, 2)})", "note(6)", "stop()"],
                   [r"transpose(-7, {flow(cell(0,2), \right, 1)})", "note(2,step:1)"],
                   ["note(1,step:1)"])
        first, = e.advance()
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "flow.json"
            write(p, snapshot(e))
            resumed = load(p)
        tail = self.finish(e)
        self.assertEqual(tail, self.finish(resumed))
        self.assertEqual([(v.beat, v.semitones) for v in [first,*tail]], [(0,5),(1,12),(2,0)])
        project = engine(["note(1,step:2)", "stop()"], ["note(2,step:2)"]).project
        project["song"] = dict(beatsPerBar=4, scenes={"A":[0],"B":[0]},
                               entryCells={s:{"0":rf"transpose({n}, {{flow(cell(0,1), \right, 4)}})"}
                                           for s,n in (("A",7),("B",-5))},
                               timeline=[dict(scene=s,beats=1) for s in ("A","B")])
        self.assertEqual([v.semitones for v in self.finish(Engine(project))], [7,-5])
        with self.assertRaises(ValueError):
            entry_instruction("transpose(12, {note(3)})")

    def test_silent_cells_and_invalid_intervals(self):
        e = engine(["transpose(7, {pitch = 3})", "transpose(12, {rest(1/2)})",
                    "transpose(-3, {>})", "transpose(7, {})", "note(pitch)", "stop()"])
        note, = self.finish(e)
        self.assertEqual((note.beat,note.degree,note.semitones),(F(1,2),3,0))
        for s in ("transpose(true, {note(3)})", "transpose(7, note(3))", "x = transpose(3, {emit(0)})",
                  "cell(0,0).transpose()", "cell(0,0).transpose(false)"):
            with self.subTest(s=s), self.assertRaises(ValueError):
                engine([s])
        score = engine(["bad = true", "here.offset(1,0).transpose(bad)", "note(1)"])
        before = dict(score.grid)
        self.assertEqual(score.advance(), [])
        self.assertTrue(score.heads[0].error)
        self.assertEqual(score.grid, before)

    def test_source_notation_and_flow_preview(self):
        n = parse("transpose(semitones: +7, instruction: {emit(60)})")
        self.assertEqual(parse(source(n)), n)
        label, detail, degrees, _, _ = notation(n)
        self.assertEqual((label, detail), ("↗ 60", "+7 st"))
        midi = {"pitch":{"mode":"midi"}}
        self.assertEqual(pitch_colours(degrees, midi, written_interval(n)), pitch_colours([67], midi))
        flow = parse(r"transpose(-5, { flow(world.cell(1,1), \up, 2) })")
        self.assertEqual(preview_launch(flow, (0,0), None, (4,4)), ((1,1),"up"))
