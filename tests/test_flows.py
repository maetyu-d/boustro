import tempfile
import unittest
from fractions import Fraction as F
from pathlib import Path

from tests.test_boustro import engine
from boustro.core import Engine
from boustro.files import EXAMPLES, engine_at_section, load, snapshot, write


class TimedFlows(unittest.TestCase):
    def performance(self, score):
        events = []
        while score.next_due() is not None:
            self.assertLessEqual(score.next_due(), 16, "score failed to finish")
            events.extend(score.advance())
            for head in score.heads.values():
                self.assertFalse(head.error, head.error)
        return [(e.beat, e.degree) for e in events]

    def test_four_direction_example(self):
        score = load(EXAMPLES / "showcases/timed-flows.json")
        degrees = [0, 2, 4, 6, 6, 4, 2, 0, 7, 5, 3, 0, 0, 3, 5, 7]
        self.assertEqual(self.performance(score), [(F(i, 2), d) for i, d in enumerate(degrees)])
        self.assertEqual(score.now, 8)

    def test_compass_rose_retraces_its_melody_with_four_way_flows(self):
        score = load(EXAMPLES / "showcases/compass-rose.json")
        starts, melody = [], []
        while score.next_due() is not None:
            self.assertLessEqual(score.next_due(), 32)
            score.trace.clear()
            batch = score.advance()
            for head in score.heads.values():
                self.assertFalse(head.error, head.error)
            notes = [e for e in batch if e.lane == (0,)]
            cells = [cell for _, i, kind, cell in score.trace if i == 0 and kind == "event"]
            self.assertEqual(len(notes), len(cells))
            for event, cell in zip(notes, cells):
                route = score.heads[0].flow_returns[-1]
                if event.beat == route.start:
                    starts.append((event.beat, route.heading))
                melody.append((cell, event.degree))
        headings = ["right", "down", "left", "up", "down", "right", "up", "left"]
        self.assertEqual(starts, list(zip(range(0, 32, 4), headings)))
        self.assertEqual(len(set(cell for cell, _ in melody)), 16)
        self.assertEqual(melody[16:], melody[:16][::-1])
        self.assertEqual(score.now, 32)

    def test_curved_flows_wrap_each_edge_and_return_in_grid_and_arrangement(self):
        for direction, start, wrapped in (
            ("up", (2, 0), (2, 2)), ("down", (2, 2), (2, 0)),
            ("left", (0, 1), (3, 1)), ("right", (3, 1), (0, 1)),
        ):
            for entry in ("grid", "arrangement"):
                with self.subTest(direction=direction, entry=entry):
                    x, y = start
                    flow = rf"flow(world.cell({x}, {y}), \{direction}, 2, curve:[3,1])"
                    rows = [[""] * 4 for _ in range(3)]
                    resume = (1, 0) if entry == "grid" else (0, 0)
                    rows[0][0] = flow
                    rows[0][resume[0]] = "note(9, step:1)"
                    rows[y][x] = "note(2, step:1)"
                    rows[wrapped[1]][wrapped[0]] = "note(5, step:1)"
                    project = engine(*rows).project
                    if entry == "arrangement":
                        project["song"] = dict(beatsPerBar=4, scenes={"A":[0]},
                                               entryCells={"A":{"0":flow}},
                                               timeline=[dict(scene="A", beats=3)])
                    score = Engine(project)
                    for beat, cell, pitch, heading in (
                        (0, start, 2, direction), (F(3,2), wrapped, 5, direction),
                        (2, resume, 9, "right"),
                    ):
                        score.trace.clear()
                        self.assertEqual(score.next_due(), beat)
                        event, = score.advance()
                        self.assertEqual((event.beat, event.degree), (beat, pitch))
                        self.assertIn((beat, 0, "event", cell), score.trace)
                        self.assertEqual(score.heads[0].direction, heading)

    def test_borrowed_seconds_alternates_curves_on_the_same_eight_cells(self):
        score = load(EXAMPLES / "showcases/borrowed-seconds.json")
        speeds = [8, 6, 4, 3, 2, 3, 4, 6, 8]
        passes = [2, 2, 2, 4, 4, 4, 2, 2, 2]
        route = [(0, 1), (1, 1), (2, 1), (3, 1), (4, 2), (3, 3), (2, 3), (1, 3)]
        pitches = [62, 69, 72, 71, 69, 65, 64, 62]
        offsets = ([0, 9, 17, 24, 30, 35, 39, 42], [0, 2, 5, 9, 14, 20, 27, 35])
        expected, expected_calls, beat = [], [], 0
        for duration, repeats in zip(speeds, passes):
            for i in range(repeats):
                expected_calls.append((beat, (1 + i % 2, 0)))
                expected.extend((beat + F(offset * duration, 44), cell, pitch)
                                for offset, cell, pitch in zip(offsets[i % 2], route, pitches))
                beat += duration

        actual, pulse, calls, accents, cutoffs, claps = [], [], [], [], [], []
        while score.next_due() is not None:
            score.trace.clear()
            events = score.advance()
            for head in score.heads.values():
                self.assertFalse(head.error, head.error)
            positions = [data for _, part, kind, data in score.trace if part == 0 and kind == "event"]
            melody = [event for event in events if event.sequence == "melody"]
            self.assertEqual(len(positions), len(melody))
            actual.extend((event.beat, pos, event.degree) for pos, event in zip(positions, melody))
            accents.extend(dict(event.controls)["amp"] for event in melody)
            cutoffs.extend(dict(event.controls)["cutoff"] for event in melody)
            pulse.extend(event.beat for event in events if event.sequence == "quarter_pulse")
            claps.extend(event.beat for event in events if event.sequence == "backbeat")
            calls.extend((t, data[:2]) for t, part, kind, data in score.trace
                         if part == 0 and kind == "visit" and data[:2] in ((1, 0), (2, 0)))
        self.assertEqual(actual, expected)
        self.assertEqual(accents, [F(x,1000) for x in (220,170,205,160,190,180,160,210)] * sum(passes))
        self.assertEqual(cutoffs, [720 + 2400 * F(offset,44) for n in passes
                                   for i in range(n) for offset in offsets[i % 2]])
        self.assertEqual(claps, [i for i in range(beat)
                                 if i % 2 or i % 8 == (2 if (i // 16) % 2 else 6)])
        self.assertEqual(calls, expected_calls)
        self.assertEqual(pulse, list(range(beat)))
        self.assertEqual(score.now, beat)

    def test_weighted_clock_for_chords_ratchets_holds_and_rest_after_snapshot(self):
        score = engine(["shape = [3,1]", r"flow(cell(0,1), \right, 2, curve:shape)", "note(9)", "stop()"],
                       ["note([0,4], step:3/2, hits:3, hold:3/4)", "rest(1/4)", "emit(5,hold:3/4)", "wait(4)"])
        first = score.advance()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "curve.json"
            write(path, snapshot(score))
            restored = load(path)
        tail = []
        while score.next_due() is not None:
            self.assertEqual(score.next_due(), restored.next_due())
            batch = score.advance()
            self.assertEqual(batch, restored.advance())
            self.assertFalse(score.heads[0].error)
            tail.extend(batch)
        expected = [(t, d, hold) for t, hold in [(0,F(9,8)), (F(3,4),F(7,8)), (F(3,2),F(3,8))]
                    for d in (0,4)]
        self.assertEqual([(e.beat,e.degree,e.hold) for e in first + tail],
                         expected + [(F(15,8),5,F(5,8)), (2,9,F(1,4))])

    def test_capture_replay_on_curved_clock(self):
        score = engine(["note(0)", "note(1)", "note(2)", "note(3)", "p = capture(main,start:0,end:1)",
                        r"flow(cell(0,1), \right, 1, curve:[1,3])", "note(7)", "stop()"], ["play(p)"])
        self.assertEqual(self.performance(score), list(zip(
            [0,F(1,4),F(1,2),F(3,4),1,F(9,8),F(5,4),F(13,8),2], [0,1,2,3,0,1,2,3,7])))

    def test_nested_clock_resumes_at_outer_phase(self):
        score = engine([r"flow(cell(0,1), \right, 2, curve:[3,1])", "note(9)", "stop()"],
                       [r"flow(cell(0,2), \right, 3/2, curve:[1,2])", "note(4,step:1/2)", "note(5,step:1)"],
                       ["rest(3/4)", "note(7,step:2)"])
        self.assertEqual(self.performance(score), [(F(1,2),7),(F(3,2),4),(F(7,4),5),(2,9)])

    def test_curved_arrangement_entry_starts_on_downbeat_when_cued(self):
        project = engine(["note(0,step:4,hits:4)", "note(9,step:4)"],
                         ["note(3,step:1/2)", "note(5,step:1/2)"]).project
        project["song"] = dict(beatsPerBar=4, scenes={"Intro":[0], "Answer":[0]},
                               entryCells={"Answer":{"0":r"flow(cell(0,1), \right, 1, curve:[3,1])"}},
                               timeline=[dict(scene="Intro", beats=1), dict(scene="Answer", beats=3)])
        score = Engine(project)
        from_answer = engine_at_section(score, 1)
        answer = [(1, 3), (F(7, 4), 5), (2, 9)]
        self.assertEqual(self.performance(score), [(0, 0), *answer])
        self.assertEqual(self.performance(from_answer), answer)

    def test_older_snapshot_with_active_flow_uses_written_timing(self):
        score = engine(["rest(1)", r"flow(cell(0,1), \right, 1)", "note(9)", "stop()"],
                       ["note(3,step:1/2)", "note(5,step:1/2)"])
        score.advance()
        score.advance()
        data = snapshot(score)
        for _, head in data["state"]["heads"][1]:
            for route in head[1]["flow_returns"][1]:
                del route[1]["knots"], route[1]["start"], route[1]["resume_step"]
            del head[1]["step_index"]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "legacy.json"
            write(path, data)
            resumed = load(path)
        self.assertEqual(self.performance(resumed), self.performance(score))

    def test_linear_curve_compatibility_and_invalid_curves(self):
        tail = ["note(4)", "stop()"]
        row = ["note(7,hits:3)", "rest(1/6)", "note(3)"]
        plain = self.performance(engine([r"flow(cell(0,1), \right, 2/3)", *tail], row))
        for linear in [r"\linear", "[3/7, 3/7]"]:
            self.assertEqual(self.performance(engine([r"flow(cell(0,1), \right, 2/3, curve:" + linear + ")", *tail], row)), plain)
        for bad in [r"\unknown", "2", "[]", "[1,0]", "[-2,1]", "[true]"]:
            with self.subTest(curve=bad), self.assertRaises(ValueError):
                engine([r"flow(cell(0,0), \right, 1, curve:" + bad + ")"])
        score = engine(["shape = [1,-1]", r"flow(cell(0,1), \right, 1, curve:shape)"], ["note(7)"])
        self.assertEqual(score.advance(), [])
        self.assertEqual(score.heads[0].flow_returns, [])
        self.assertEqual((score.heads[0].x,score.heads[0].status), (1,"paused"))

    def test_local_origin_turn_wrap_and_caller_state(self):
        score = engine(
            ["stop()", "p = cell(0, 1)", r"d = \left", "flow(p, d, 2/3)", "emit(a)", ""],
            ["note(2, step: 1/3)", "a = 8", "", "", "", "^"],
            ["", "", "", "", "", "note(3, step: 1)"],
        ).project
        score["sequences"][0].update(x=1, width=5)
        score["playheads"][0]["x"] = 1
        # From world (1,1), go left through the note, wrap to the up arrow,
        # then take a vertical wrap through the top-right cell.
        self.assertEqual(self.performance(Engine(score)), [(0,2),(F(1,3),3),(F(2,3),8)])

    def test_live_edits_and_stop_wait_until_return(self):
        score = engine([r"flow(here.offset(0, 1), \right, 3/2)", "note(9)", "stop()"],
                       ["note(0, step:1/3)", "note(1, step:1/3)", "stop()"])
        score.edit([(1, 1, "note(7, step:1/3)")], F(1,3))
        self.assertEqual(self.performance(score), [(0,0),(F(1,3),7),(F(3,2),9)])

    def test_nested_deadlines_ratchets_holds_and_snapshot(self):
        for inner, expected in [("1/3", [(F(1,3),5)]), ("4", [(F(1,3),2)])]:
            with self.subTest(inner=inner):
                score = engine([r"flow(cell(0,1), \right, 1/2)", "note(9)", "stop()"],
                               [r"flow(world.cell(0,2), \right, " + inner + ")", "note(5,step:7)"],
                               ["note(2, step:1, hits:6, hold:2)"])
                first, = score.advance()
                self.assertEqual((first.beat, first.hold), (0,2))
                with tempfile.TemporaryDirectory() as tmp:
                    path = Path(tmp) / "flow.json"
                    write(path, snapshot(score))
                    resumed = load(path)
                tail = self.performance(score)
                self.assertEqual(tail, self.performance(resumed))
                self.assertEqual(tail, [(F(1,6),2), *expected, (F(1,2),9)])

    def test_phrase_onsets_clipped_at_flow_return(self):
        score = engine(["note(0)", "note(1)", "note(2)", "note(3)",
                        "motif = capture(main, start:0, end:1)",
                        r"flow(cell(0,1), \right, 1/2)", "note(7)", "stop()"],
                       ["play(motif)"])
        self.assertEqual(self.performance(score),
                         [(F(i,4),d) for i,d in enumerate([0,1,2,3,0,1,7])])

    def test_section_entry_redirects_inflight_parts_and_replaces_flows(self):
        project = engine(["note(0,step:4,hits:8)", "note(9,step:4)", "stop()"],
                         ["note(2,step:4,hits:8)", "note(3,step:4)"]).project
        project["song"] = dict(beatsPerBar=4, scenes={"A":[0],"B":[0],"C":[0],"D":[]},
                               entryCells={"B":{"0":r"flow(cell(0,1), \right, 4)"}},
                               timeline=[dict(scene="A",beats=1), dict(scene="B",beats=1),
                                         dict(scene="C",beats=2,overrides={"0":dict(enabled=True,source=r"flow(cell(1,1), \left, sectionLength/2)")}),
                                         dict(scene="D",beats=1)])
        full = Engine(project)
        from_section = engine_at_section(full, 2)
        self.assertEqual(self.performance(full), [(0,0),(F(1,2),0),(1,2),(F(3,2),2),(2,3),(3,9)])
        self.assertEqual(self.performance(from_section), [(2,3),(3,9)])

    def test_bad_arguments_fail_without_moving_and_recursion_is_bounded(self):
        for call in [r"flow(cell(0,0), \up, curve: \accelerate)", r"x = flow(cell(0,0), \up, 1)",
                     r"flow(1, \up, 1)", r"flow(cell(0,0), \diagonal, 1)", r"flow(cell(0,0), \up, 0)"]:
            with self.subTest(call=call), self.assertRaises(ValueError):
                engine([call])
        for args in [r"cell(4,0), \left, 1", r"cell(0,0), \up, n", r"n, \up, 1"]:
            score = engine(["n = 0", "flow("+args+")"])
            self.assertFalse(score.advance())
            head = score.heads[0]
            self.assertEqual((head.x,head.y,head.direction,head.due,head.flow_returns), (1,0,"right",0,[]))
            self.assertEqual(head.status, "paused")
        score = engine([r"flow(cell(0,0), \down, 99)"])
        score.advance()
        self.assertIn("nesting limit", score.heads[0].error)
