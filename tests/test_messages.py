"""Messages for common mistakes say what is wrong and what to do."""

import unittest

from boustro.core import Engine
from boustro.syntax import Error, parse
from tests.test_guide import play, score

GRID = r"""
note(0                       note( is missing its closing )
note([0, 2)                  The list is missing its closing ]
note(0))                     There's an extra )
note(0, step 1)              Write a colon after step, as in step: 1
note(0 step: 1)              Add a comma before step
note 0                       note needs brackets, as in note(0)
Note(0)                      Did you mean note?
note(0); note(1)             A grid cell holds one instruction
note()                       note is missing a note number
note(0, step: 1/)            A value is missing before )
note(0, @)                   boustro doesn't use the character @
note(0, stp: 1)              has no setting called stp. Did you mean step?
note(0, amp: 3)              amp must be between 0 and 1
note(1/0)                    Can't divide by 0
note(3/2 % 2)                Expected a whole number, not 3/2
use(\kick)                   no instrument called kick. Did you mean kick309?
ramp(\cutof, to: 9, beats: 1)  Did you mean cutoff?
ramp(\cutoff, to: 99999, beats: 1)  must be between 40 and
scale(\dorain)               There's no scale called dorain. Did you mean dorian?
note(C4)                     only works as the root of a scale
branch(1, \up, \down)        Expected a question such as t % 4 == 0
branch(t = 3, \up, \down)    Use == to compare two values
chord(0)                     chord needs a scale first
play(riff)                   Nothing is called riff yet
x = 1                        went round without reaching a note, rest or wait
"""


class Messages(unittest.TestCase):
    def test_mistakes(self):
        for line in GRID.strip().split("\n"):
            source, message = (part.strip() for part in line.split("  ", 1))
            with self.subTest(source), self.assertRaises((Error, AssertionError)) as caught:
                play(score({(0, 0): source}, {}), 1)
            self.assertIn(message, str(caught.exception))
            # A score has several instruments, but one mistake is reported once.
            self.assertEqual(str(caught.exception).count(message), 1)

    def test_near_misses_use_names_from_the_score(self):
        project = score({(0, 0): "melody = 3", (1, 0): "note(meldy)"}, {})
        with self.assertRaisesRegex(AssertionError, "Did you mean melody?"):
            play(project, 1)
        with self.assertRaisesRegex(Error, "Did you mean ping?"):
            Engine(score({(0, 0): "pign(1)", (0, 1): "def ping(n) { note(n) }"}, {}))

    def test_arrangement_code_may_hold_several_instructions(self):
        with self.assertRaisesRegex(Error, "Start a new line, or type a semicolon"):
            parse("gain(-6) set(step: 1)", entry=True)

    def test_heavy_cells_are_not_called_loops(self):
        project = score({(0, 0): "note(0, hits: 60)"}, {})
        project["workLimit"] = 32
        with self.assertRaisesRegex((Error, AssertionError), "too much work"):
            play(project, 1)


if __name__ == "__main__":
    unittest.main()
