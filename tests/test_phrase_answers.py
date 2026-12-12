import unittest
from fractions import Fraction as F

from boustro.core import Engine
from boustro.files import EXAMPLES, load


class PhraseAnswers(unittest.TestCase):
    def setUp(self):
        self.project = load(EXAMPLES / "copper-return-phrase-answers.json").project

    def change_cell(self, x, source):
        next(c for c in self.project["cells"] if (c["x"], c["y"]) == (x, 0))["source"] = source

    def answers(self):
        engine = Engine(self.project)
        held, followed = [], []
        while engine.next_due() is not None:
            for event in engine.advance():
                if event.sequence == "answer":
                    self.assertEqual(event.binding, "acidGate")
                    if 8 <= event.beat < 12:
                        held.append((event.beat - 8, event.hold))
                    if 24 <= event.beat < 28:
                        followed.append((event.beat - 24, event.degree, dict(event.controls)["amp"]))
            self.assertFalse(any(h.error for h in engine.heads.values()))
        return held, followed

    def test_move_one_stroke_and_change_its_strength(self):
        held, followed = self.answers()
        self.assertEqual(held, [(1, F(35, 12))])
        self.assertEqual([onset for onset, _, _ in followed],
                         [1, 2, F(8, 3), 3, F(10, 3), F(11, 3)])
        self.assertEqual([pitch for _, pitch, _ in followed], [67, 63, 70, 67, 67, 63])
        self.change_cell(2, "note(48, step:1/2, hold:1/6, amp:0.06)")
        self.change_cell(3, "note(52, step:1/2, hold:1/6, amp:0.20)")
        followed[2] = (F(5, 2), 70, F(1, 5))
        self.assertEqual(self.answers(), (held, followed))

    def test_extend_last_stroke_only_lengthens_sustain(self):
        _, followed = self.answers()
        self.change_cell(6, "note(53, step:1/3, hold:3/4, amp:0.12)")
        self.assertEqual(self.answers(), ([(1, F(41, 12))], followed))

    def test_empty_roll_preserves_section_time(self):
        for index in range(1, 7):
            self.change_cell(index, "rest(1/2)")
        self.assertEqual(self.answers(), ([], []))
