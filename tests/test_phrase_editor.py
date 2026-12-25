import unittest
from fractions import Fraction as F

from boustro.audition import phrase_events
from boustro.core import EMPTY, parse, source
from boustro.files import captured_project, load
from boustro.history import EditHistory
from boustro.phrases import cell_phrase, converted_row, needs_step, unused_name
from tests.test_boustro import engine
from tests.test_composition import play
from tests.test_written_phrases import heard

RIFF = "def riff = phrase([0,60],[2,[62,72],hold:1],beats:4)"


class PhraseEditor(unittest.TestCase):
    def test_tools_read_a_cell_without_moving_the_performance(self):
        e = engine(["set(amp:0.2)", "play(riff.transpose(2))", RIFF, "transpose(5,{play(riff)})", "note(1)", "play(gone)",
                    "play(riff.randomise(target:\\pitch))"])
        play(e, 1)
        h = e.heads[0]
        rng, work = h.rng.getstate(), e.work
        name, phrase = cell_phrase(e, h, e.grid[2, 0])
        self.assertEqual((name, phrase.w * phrase.span), ("riff", 4))
        self.assertEqual([(v.beat, v.degree, v.hold, dict(v.controls)["amp"]) for v in phrase_events(phrase)],
                         [(0, 60, F(1, 4), F(1, 5)), (2, 62, 1, F(1, 5)), (2, 72, 1, F(1, 5))])
        self.assertEqual([v.beat for v in phrase_events(phrase, True)][0], 1 + F(3, 4))
        self.assertEqual({v.semitones for v in phrase_events(cell_phrase(e, h, e.grid[1, 0])[1])}, {2})
        self.assertEqual({v.semitones for v in phrase_events(cell_phrase(e, h, e.grid[3, 0])[1])}, {5})
        cell_phrase(e, h, e.grid[6, 0])
        self.assertIsNone(cell_phrase(e, h, e.grid[4, 0]))
        self.assertIsNone(cell_phrase(e, h, EMPTY))
        with self.assertRaisesRegex(ValueError, "gone"):
            cell_phrase(e, h, e.grid[5, 0])
        self.assertEqual((h.rng.getstate(), e.work), (rng, work))
        project = captured_project(e, phrase)
        self.assertEqual(project["playheads"][0]["instrument"], h.binding)

    def convert(self, *cells, name="riff"):
        e = engine(cells)
        row = [((x, 0), e.grid.get((x, 0), EMPTY)) for x in range(len(cells))]
        e.work = 0
        return e, converted_row(e, row, name, e.heads[0].step)

    def test_convert_plays_the_same_events_and_undoes(self):
        cells = ["note(60,step:1/2,amp:0.1)", "rest(1/3)", "", "note([62,65],step:1,hold:2,amp:0.1)",
                 "note(50,step:1/2,hits:2,amp:[0.1,0.05])", "wait(2/3)", "rest()", "note(7,amp:0.2)"]
        e, changes = self.convert(*cells)
        before = heard(play(engine(cells + ["stop()"])))
        history = EditHistory(e)
        history.submit(changes, 0)
        history.submit([], 0)
        self.assertEqual(changes[0], (0, 0, "play(riff)"))
        self.assertEqual([c[2] for c in changes[2:]], [None] * 6)
        after = engine([c[2] or "" for c in changes] + ["stop()"])
        self.assertEqual(heard(play(after)), before)
        self.assertTrue(needs_step([(0, parse("rest()"))]) and not needs_step([(0, parse("rest(1)"))]))

    def test_convert_shares_common_values(self):
        _, changes = self.convert("note(1,step:1/4,amp:0.1)", "note(2,step:1/4,amp:0.1)", "note(3,step:1/2,amp:0.3)", "rest(9/4)")
        self.assertEqual(changes[1][2], "def riff = phrase([0, 1], [0.25, 2], [0.5, 3, amp: 0.3], beats: 3.25, amp: 0.1)")

    def test_convert_writes_even_rows_as_steps(self):
        cells = ["note(1,step:1/2,amp:0.2,hold:0.1)", "rest(1/2)", "note(4,step:1/2,amp:0.1,hold:0.1)", "rest(1/2)"] * 2
        _, changes = self.convert(*cells)
        self.assertEqual(changes[1][2], "def riff = steps([1, 4, 1, 4], step: 1, amp: [0.2, 0.1], hold: 0.1)")

        _, changes = self.convert("note(1,step:1/2)", "note(4,step:1/2)", "rest(1)", "note(5,step:1/2)", "rest(3/2)")
        self.assertEqual(changes[1][2], "def riff = phrase([0, 1], [0.5, 4], [2, 5], beats: 4)")

    def test_convert_refuses_other_cells(self):
        for text in ("note(t)", "note(rand(3))", "stop()", ">", "x = 1", "play(riff)", "emit(1)", "transpose(2,{note(1)})", "rest(t)"):
            with self.subTest(text), self.assertRaisesRegex(ValueError, r"\(1, 0\)"):
                self.convert("note(1)", text)
        with self.assertRaisesRegex(ValueError, "at least one note"):
            self.convert("rest(1)", "")
        with self.assertRaisesRegex(ValueError, "name"):
            self.convert("note(1)", "note(2)", name="my riff")
        with self.assertRaisesRegex(ValueError, "already in use"):
            e = engine(["note(1)", "note(2)", RIFF])
            converted_row(e, [((x, 0), e.grid[x, 0]) for x in (0, 1)], "riff", F(1))
        self.assertEqual(unused_name(engine(["def phrase1 = phrase(beats:1)"])), "phrase2")

    def test_tools_read_a_named_variation(self):
        e = engine([RIFF, "def fill = riff.without(0)", "stop()"])
        name, phrase = cell_phrase(e, e.heads[0], e.grid[1, 0])
        self.assertEqual((name, [v.beat for v in phrase_events(phrase)]), ("fill", [2, 2]))
