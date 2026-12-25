"""Trapdoor's form lives in its grid, so check that every part moves between its rows on time."""

import unittest
from collections import defaultdict

from boustro.files import EXAMPLES, load

START, LIFT, BREAK, BACK, LIFT2, END = 32, 96, 128, 160, 192, 256


class Trapdoor(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.engine = e = load(EXAMPLES / "showcases/trapdoor.json")
        cls.rows, cls.notes = defaultdict(list), defaultdict(list)
        names = {pos: name for name, pos in e.places.items()}
        while (due := e.next_due()) is not None and due < 400:
            for event in e.advance(audio=True):
                if hasattr(event, "degree"):
                    cls.notes[event.lane[0]].append(event.beat)
            for beat, head, kind, visit in e.trace:
                if kind == "visit" and beat == due and visit[:2] in names:
                    row = (beat, names[visit[:2]])
                    if row not in cls.rows[head][-20:]:
                        cls.rows[head].append(row)

    def starts(self, head, name):
        return [beat for beat, row in self.rows[head] if row == name]

    def test_it_finishes_without_errors(self):
        self.assertEqual([(h.status, h.error) for h in self.engine.heads.values()], [("stopped", "")] * 6)

    def test_parts_reach_the_chorus_together(self):
        for head, row in ((0, "lift"), (3, "climb"), (4, "soar")):
            self.assertEqual(self.starts(head, row)[:2], [LIFT, LIFT + 16], row)
            self.assertIn(LIFT2, self.starts(head, row))
        self.assertEqual(self.starts(5, "sparks")[0], LIFT)

    def test_parts_leave_and_return_on_the_bar(self):
        drums, hats, bass, pluck = (self.notes[i] for i in (1, 2, 3, 5))
        for part in (drums, hats, bass, pluck):
            self.assertFalse([b for b in part if BREAK <= b < BACK])
        self.assertEqual(drums[0], START)
        for part in (drums, hats, bass):
            self.assertIn(BACK, part)
        self.assertLess(drums[-1], END)
        self.assertLess(pluck[-1], END)

    def test_fills_and_answers_vary_but_keep_time(self):
        fills = sorted(self.starts(1, "roll") + self.starts(1, "tumble"))
        self.assertEqual(fills, [b for b in range(START + 12, END, 16) if not BREAK <= b < BACK])
        for head, names in ((1, ("roll", "tumble")), (4, ("rise", "settle"))):
            self.assertTrue(all(self.starts(head, name) for name in names))
        self.assertTrue(self.starts(2, "flutter") and self.starts(5, "glint"))

    def test_choir_voices_leave_their_reverb_to_the_shared_hall(self):
        # A choir voice with its own reverb stays alive for two more chords,
        # which overloaded the sound server in the busy sections.
        setup = str(self.engine.project["cells"][0]["source"])
        self.assertIn("revMix: 0", setup)
        self.assertIn("release: 1.2", setup)


if __name__ == "__main__":
    unittest.main()
