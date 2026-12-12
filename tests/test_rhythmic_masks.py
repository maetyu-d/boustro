import tempfile
import unittest
from fractions import Fraction as F
from pathlib import Path

from tests.test_boustro import engine
from boustro.core import Engine
from boustro.files import load, snapshot, write
from boustro.notation import notation, written_interval
from boustro.syntax import parse, source


class RhythmTests(unittest.TestCase):
    def finish(self, score):
        events = []
        while score.next_due() is not None:
            self.assertLess(score.next_due(), 20)
            events.extend(score.advance())
            for head in score.heads.values():
                self.assertFalse(head.error, head.error)
        return events

    def test_nested_flow_positions_and_snapshot(self):
        score = engine(
            [r"flow(cell(0,1), \right, 4, curve:[3,1])", "note(9)", "stop()"],
            ["rest(1)", r"flow(cell(0,2), \right, 1)", "note(flowStep, amp:flowProgress,step:4)"],
            [">", "emit(flowStep)", "wait(1/2)", "note(flowStep, amp:flowProgress,step:1)"])
        self.assertEqual(score.advance(), [])
        emitted, = score.advance()
        self.assertEqual((emitted.beat, emitted.degree), (F(3,2), 0))
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "nested.json"
            write(path, snapshot(score))
            resumed = load(path)
        events = self.finish(score)
        self.assertEqual(events, self.finish(resumed))
        self.assertEqual([(e.beat, e.degree, dict(e.controls)["amp"]) for e in events[:2]],
                         [(2, 1, F(1,2)), (F(5,2), 2, F(5,8))])
        self.assertEqual(events[-1].beat, 4)

    def test_masked_chord_and_ratchet_keep_curved_time(self):
        score = engine(
            [r"flow(cell(0,1), \right, 4, curve:[1,3])", "note(9)", "stop()"],
            ["mask([1,0,1,0], {note([flowStep,7],step:1,hits:2,hold:1/2)})"] * 4)
        events = self.finish(score)
        self.assertEqual([(e.beat, e.degree) for e in events],
                         [(beat, degree) for beat, step in [(0,0), (F(1,4),0), (1,2), (F(7,4),2)]
                          for degree in (step, 7)] + [(4, 9)])
        self.assertEqual([e.hold for e in events[:-1]], [F(1,4)]*4 + [F(3,4)]*4)

    def test_rotation_is_signed_and_timed_slots_are_per_head(self):
        for rotation, hits in [(0,[0,3]), (1,[1]), (-1,[2]), (7,[1])]:
            with self.subTest(rotation=rotation):
                masked = "mask([1,0,0], {note(5,step:1)}, rotate:rotation)"
                score = engine(["rotation = " + str(rotation), *([masked] * 4), "stop()"],
                               ["rest(1/2)", "note(8,step:2)", "stop()"])
                score.add_head(0, 1, "right", "main", "glass", True)
                events = self.finish(score)
                self.assertEqual([e.beat for e in events if e.lane == (0,)], hits)
                self.assertEqual([e.beat for e in events if e.lane == (1,)], [F(1,2)])
                self.assertEqual(score.now, 4)

    def test_shared_mask_phase_through_phrase_rest_emit_and_flow(self):
        score = engine(["note(1,step:1)", "p = capture(main,start:0,end:1)",
                        "mask([1,0], {play(p)})", "mask([1,0], {play(p)})", "emit(4)", "rest(1)",
                        r"flow(cell(0,1), \right, 1)", "mask([0,1], {note(7,step:1)})", "stop()"],
                       ["mask([1,0], {note(flowStep,step:1/2)})"] * 2)
        self.assertEqual([(e.beat,e.degree) for e in self.finish(score)],
                         [(0,1),(2,1),(3,4),(4,0),(5,7)])
        self.assertEqual(score.now, 6)

    def test_arrangement_replacement_preserves_underlying_phase(self):
        project = engine(["note(1,step:4)", "mask([0,1], {note(8,step:1)})", "stop()"],
                         ["note(flowStep, amp:flowProgress, step:1/2)"] * 3).project
        project["song"] = dict(beatsPerBar=4, scenes={s:[0] for s in "ABC"},
                               entryCells={s:{"0":rf"flow(cell(0,1), \right, {length})"}
                                           for s,length in [("B",4),("C",1)]},
                               timeline=[dict(scene=s,beats=n) for s,n in [("A",1),("B",1),("C",3)]])
        events = self.finish(Engine(project))
        self.assertEqual([(e.beat,e.degree) for e in events],
                         [(0,1),(1,0),(F(3,2),1),(2,0),(F(5,2),1),(3,8)])
        self.assertEqual([dict(e.controls)["amp"] for e in events[1:-1]],
                         [0,F(1,8),0,F(1,2)])

    def test_mask_validation_round_trip_and_grid_edits(self):
        for body in ("[]", "[1,2]", "[1/2]", r"[\yes]", "1"):
            with self.subTest(body=body), self.assertRaises(ValueError):
                engine([f"mask({body}, {{note(1)}})"])
        for cell in ("mask([1], {stop()})", "mask([0], {emit(7)})", "mask([1],note(3))",
                     "mask([1], {note(1)}, rotate:1/2)", "mask([1], {note(1,step:0)})",
                     "x = mask([1], {note(1)})", "flowStep = 1", "flowProgress = 1"):
            with self.subTest(cell=cell), self.assertRaises(ValueError):
                engine([cell])
        for name in ("flowStep", "flowProgress"):
            score = engine(["note(" + name + ")"])
            self.assertEqual(score.advance(), [])
            self.assertIn("requires an active flow", score.heads[0].error)
        bad = engine(["pat = [2]", "mask(pat, {note(1,hits:3)})"])
        self.assertEqual(bad.advance(), [])
        self.assertIn("mask steps", bad.heads[0].error)
        self.assertFalse(bad.queue)
        self.assertEqual(bad.heads[0].step_index, 0)
        src = "mask([true,false], {transpose(7, {note(2)})}, rotate:0)"
        instr = parse(src)
        self.assertEqual(parse(source(instr)), instr)
        self.assertIn("Mask", notation(instr)[1])
        self.assertEqual(written_interval(instr), 7)
        score = engine([r"cell(1,0).set(\degree,3)", src, "stop()"])
        event, = self.finish(score)
        self.assertEqual((event.degree,event.semitones), (3,7))
