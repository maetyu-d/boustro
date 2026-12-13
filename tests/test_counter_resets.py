from fractions import Fraction as F
from pathlib import Path
import tempfile
import unittest

from boustro.core import parse
from boustro.files import load, snapshot, write
from boustro.song import entry_instruction
from tests.test_boustro import engine


def advance_to(e, end):
    while e.next_due() is not None and e.next_due() <= end:
        e.advance()
    for head in e.heads.values():
        assert not head.error, head.error


class CounterResets(unittest.TestCase):
    def test_triplets_during_rest_and_cancel(self):
        e = engine(["visits = 7", r"resetCounter(\visits, every: 1/3)", "rest(1)", "stop()"])
        advance_to(e, 0)
        h = e.heads[0]
        self.assertEqual(h.locals["visits"], 7)
        self.assertEqual(e.next_due(), F(1,3))
        advance_to(e, F(1,3))
        self.assertEqual(h.locals["visits"], 0)
        e.eval(parse("visits = 8"), h)
        e.eval(parse(r"resetCounter(\visits, every: 1/3)"), h)
        self.assertEqual(e.next_due(), F(2,3))
        e.eval(parse(r"cancelReset(\visits)"), h)
        self.assertEqual(e.next_due(), 1)
        advance_to(e, 1)
        self.assertEqual(h.locals["visits"], 8)
        self.assertIsNone(e.next_due())

    def test_reset_before_notes_and_separate_playhead_clocks(self):
        e = engine([r"resetCounter(\beat, every: 1)", r"resetCounter(\t, every: 1)", "note(2*beat+t, step: 1/2)"])
        h=e.heads[0]
        degrees=[]
        while e.next_due() <= 2:
            degrees.extend(n.degree for n in e.advance())
        self.assertEqual(degrees,[0,3,0,3,0])
        self.assertEqual(e.now,2)
        other=e._make_head(e.project["playheads"][0])
        self.assertEqual(e.eval(parse("t"),other),8)
        self.assertEqual(e.eval(parse("beat"),other),2)
        self.assertFalse(h.error)

    def test_seeded_probability_snapshot_and_phase(self):
        e=engine(["n = 1",r"resetCounter(\n, every: 1/2, chance: 1/2)","rest(64)","stop()"])
        advance_to(e,F(3,4))
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"state.json"
            write(path,snapshot(e))
            restored=load(path)
        def samples(state):
            result=[]
            for _ in range(24):
                state.eval(parse("n = 1"),state.heads[0])
                state.advance()
                result.append((state.now,state.heads[0].locals["n"]))
            return result
        values=samples(e)
        self.assertEqual(values,samples(restored))
        self.assertEqual({v for _,v in values},{0,1})
        self.assertEqual([t for t,_ in values],[1+F(i,2) for i in range(24)])

    def test_chance_endpoints_and_invalid_targets(self):
        e=engine(["n = 5","rest(4)"])
        advance_to(e,0)
        h=e.heads[0]
        rng=h.rng.getstate()
        for chance,expected in ((0,5),(1,0)):
            e.eval(parse(rf"resetCounter(\n, chance: {chance})"),h)
            self.assertEqual(h.locals["n"],expected)
            self.assertEqual(h.rng.getstate(),rng)
        for text in (r"resetCounter(\missing)",r"resetCounter(\sectionLength)",
                     r"resetCounter(\n, every: 0)",r"resetCounter(\n, chance: 2)"):
            with self.assertRaises(ValueError):
                e.eval(parse(text),h)

    def test_section_entry_reset_does_not_move_timeline(self):
        from boustro.arranger import arrangement
        from boustro.core import Engine
        from boustro.files import new_project
        project = new_project().project
        project["cells"] = [dict(x=0,y=0,source="note(0, step: 1/2, amp: sectionProgress)")]
        project["song"] = arrangement(4,"A = 0","A = 1/2\nA = 1/2",{0})
        project["song"]["entryCells"] = {"A":{"0":r"resetCounter(\sectionProgress, every: 1)"}}
        e = Engine(project)
        readings = []
        while e.next_due() is not None:
            for event in e.advance():
                readings.append((event.beat, dict(event.controls)["amp"],
                                 e.eval(parse("sectionBeat"),e.heads[0])))
        self.assertEqual(readings, [(F(i,2),F(i%2,4),F(i%4,2)) for i in range(8)])
        self.assertEqual(e.now,4)

    def test_scoped_progress(self):
        e=engine([r"flow(world.cell(0,1), \right, 4)","stop()"],["rest(1)","rest(1)"])
        advance_to(e,1)
        h=e.heads[0]
        for target in ("flowStep","flowProgress"):
            e.eval(parse(rf"resetCounter(\{target})"),h)
            self.assertEqual(e.eval(parse(target),h),0)
        advance_to(e,2)
        self.assertEqual(e.eval(parse("flowProgress"),h),F(1,4))
        self.assertEqual(e.eval(parse("flowStep"),h),1)
        advance_to(e,4)
        self.assertFalse(h.flow_returns)
        self.assertFalse(h.counter_origins)
        entry_instruction(r"resetCounter(\sectionBeat, every: 2)")
