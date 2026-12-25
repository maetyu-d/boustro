import tempfile
import unittest
from fractions import Fraction as F
from pathlib import Path

from tests.test_boustro import engine
from boustro.core import Cell, Engine, Rect
from boustro.files import load, snapshot, write
from boustro.flow_view import audible_flows, flow_cells, flow_fill, preview_launch
from boustro.syntax import parse


class FlowViewTests(unittest.TestCase):
    def test_shared_trail_keeps_the_current_cell_identifiable(self):
        first, second = object(), object()
        stacks = {0: (first,), 2: (second,)}
        paths = {id(first): [(0, 0, "right"), (1, 0, "right")],
                 id(second): [(1, 0, "down"), (1, 1, "down")]}
        cells = flow_cells(stacks, paths, focus=2)
        self.assertEqual(cells, {(0, 0): (0, False), (1, 0): (0, True), (1, 1): (2, True)})
        self.assertNotEqual(flow_fill("#ffffff", 0, False), flow_fill("#ffffff", 0, True))
        paths[id(second)].append((1, 0, "up"))
        self.assertEqual(flow_cells(stacks, paths, focus=0)[1, 0], (0, True))

    def test_previews_are_in_world_coordinates_and_do_not_execute_code(self):
        frame = Rect(4, 3, 3, 2)
        for address, expected in [
            ("world.cell(0, 2)", (0, 2)), ("cell(0, 1)", (4, 4)),
            ("here.offset(-2, 1)", (3, 4)), ("cell(3, 0)", None),
            ("world.cell(10, 1)", None), ("here.offset(-6, 1)", None),
            ("world.cell(rand(6), 1)", None), ("target", None),
        ]:
            with self.subTest(address=address):
                instr = parse(r"flow(" + address + r", \left, span)")
                self.assertEqual(preview_launch(instr, (5, 3), frame, (10, 8)),
                                 None if expected is None else (expected, "left"))

    def test_a_jump_previews_its_place(self):
        frame = Rect(0, 0, 10, 8)
        show = lambda text: preview_launch(parse(text), (5, 3), frame, (10, 8), {"fill": (0, 2)})
        self.assertEqual(show("jump(fill)"), ((0, 2), None))
        self.assertEqual(show(r"jump(fill, \down)"), ((0, 2), "down"))
        self.assertEqual(show("jump(world.cell(1, 1))"), ((1, 1), None))
        self.assertEqual(show("flow(fill)"), ((0, 2), "right"))

    def test_nested_handoff_and_lookahead_on_exact_boundaries(self):
        e = engine([r"flow(cell(0,1), \right, 4)", "stop()"],
                   ["rest(1)", r"flow(here.offset(-1,1), \down, 1)", "rest(3)"],
                   ["rest(2)"])
        e.advance()
        outer = e.heads[0].flow_returns[0]
        e.advance()
        outer2, inner = e.heads[0].flow_returns
        self.assertIs(outer2, outer)
        self.assertEqual((inner.caller, inner.target, inner.heading),
                         (Cell(1, 1), Cell(0, 2), "down"))
        e.advance()  # The scheduler has returned to the outer route at beat two.
        at = lambda beat: audible_flows(e.heads, e.trace, beat)
        stacks, trails = at(.75)
        self.assertEqual(stacks[0], (outer,))
        self.assertEqual(list(trails[id(outer)]), [(0, 1, "right")])
        stacks, trails = at(1)
        self.assertEqual(stacks[0], (outer, inner))
        self.assertEqual(list(trails[id(inner)]), [(0, 2, "down")])
        self.assertEqual(at(2)[0][0], (outer,))
        e.advance()
        self.assertFalse(at(4)[0].get(0))

    def test_dynamic_address_and_snapshot_without_visit_history(self):
        e = engine(["dest = here.offset(0,1)", r"d = \right", "span = 3",
                    "flow(dest,d,span,curve:[3,1])", "stop()"], ["rest(1)"])
        e.advance()
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "active.json"
            write(file, snapshot(e))
            restored = load(file)
        frames, _ = audible_flows(restored.heads, restored.trace, 0)
        r, = frames[0]
        self.assertEqual((r.caller, r.target, r.heading, r.end, r.knots[1]),
                         (Cell(3, 0), Cell(0, 1), "right", F(3), F(3, 4)))

    def test_arrangement_entries_replace_and_remove_at_the_audible_beat(self):
        doc = engine(["rest(8)", "stop()"], ["rest(8)"]).project
        doc['song'] = dict(beatsPerBar=4, scenes={'A':[0], 'B':[0], 'C':[]},
                           entryCells={s:{'0':r'flow(world.cell(0,1), \right, 8)'}
                                       for s in ('A','B')},
                           timeline=[dict(scene=s, beats=2) for s in ('A','B','C')])
        e = Engine(doc)
        e.advance()
        a = e.heads[0].flow_returns[0]
        e.advance()
        b = e.heads[0].flow_returns[0]
        e.advance()
        self.assertIsNone(a.caller)
        self.assertEqual(b.target, Cell(0, 1))
        for beat, frames in [(1,(a,)),(2,(b,)),(3.99,(b,)),(4,())]:
            self.assertEqual(audible_flows(e.heads, e.trace, beat)[0].get(0, ()), frames)

    def test_curved_flow_follows_performed_beats_and_turns(self):
        e = engine([r"flow(cell(0,1), \right, 2, curve:[3,1])", "stop()"],
                   ["rest(1)", "v"], ["stop()", "rest(1)"])
        e.advance()
        e.advance()  # The first written beat takes 1.5 performed beats.
        frames, trails = audible_flows(e.heads, e.trace, 1.4)
        r, = frames[0]
        self.assertEqual(r.target, Cell(0, 1))
        self.assertEqual(list(trails[id(r)]), [(0,1,'right')])
        self.assertEqual(list(audible_flows(e.heads, e.trace, 1.5)[1][id(r)]),
                         [(0,1,'right'), (1,1,'down'), (1,2,'down')])
