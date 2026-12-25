"""if(question, { yes }, { no }) runs one instruction or the other."""

import unittest

from boustro.notation import notation
from boustro.syntax import Error, parse, source
from tests.test_guide import heard, play, score

FILL = {(0, 2): "fill: note(4, step: 1/2)", (1, 2): "note(5, step: 1/2)"}


def notes(cells, beats=4):
    return heard(play(score(cells, {}), beats)[1])


def entry(text, beats=4):
    project = score({(0, 0): "note(0, step: 1)", (0, 2): "fill: note(4, step: 1)",
                     (0, 3): "def a = steps([9, 8], step: 1)"}, {})
    project["song"] = {"beatsPerBar": 4, "scenes": {"A": [0]}, "timeline": [{"scene": "A", "beats": 4}],
                       "entryCells": {"A": {"0": text}}}
    return heard(play(project, beats)[1])


class If(unittest.TestCase):
    def test_it_plays_one_instruction_or_the_other(self):
        cell = "if(t % 8 == 0, { note(7, step: 1) }, { note(0, step: 1) })"
        self.assertEqual(notes({(0, 0): cell}), "7@0 0@1 7@2 0@3")
        self.assertEqual(source(parse(cell)), source(parse(source(parse(cell)))))
        self.assertEqual(notes({(0, 0): "if(t % 8 == 0, then: { note(7, step: 1) }, else: { note(0, step: 1) })"}),
                         "7@0 0@1 7@2 0@3")

    def test_without_a_second_instruction_it_takes_no_time(self):
        self.assertEqual(notes({(0, 0): "if(t % 16 == 0, { note(7, step: 1) })", (1, 0): "note(0, step: 1)"}),
                         "7@0 0@1 0@2 0@3")

    def test_it_can_jump_flow_and_nest(self):
        self.assertEqual(notes({**FILL, (0, 0): "note(0, step: 1)", (1, 0): "if(t > 8, { jump(fill) })"}),
                         "0@0 0@1 0@2 4@3 5@7/2")
        self.assertEqual(notes({**FILL, (0, 0): "note(0, step: 1)", (1, 0): "if(t > 0, { flow(fill) })"}),
                         "0@0 4@1 5@3/2 0@2 4@3 5@7/2")
        nested = "if(t >= 0, { if(t > 4, { note(5, step: 1) }, { note(3, step: 1) }) })"
        self.assertEqual(notes({(0, 0): nested}), "3@0 3@1 5@2 5@3")
        self.assertEqual(notes({(0, 0): "transpose(12, { if(t > 2, { note(0, step: 1) }, { note(1, step: 1) }) })"}),
                         "1@0 0@1 0@2 0@3")

    def test_chance_is_repeatable(self):
        cell = {(0, 0): "if(rand(2) == 0, { note(7, step: 1) }, { note(0, step: 1) })"}
        self.assertEqual(notes(cell, 8), notes(cell, 8))
        self.assertEqual(set(notes(cell, 8).replace("@", " ").split()[::2]), {"0", "7"})

    def test_section_entries(self):
        self.assertEqual(entry("if(sectionLength == 4, { flow(fill, 2) }, { jump(fill) })"), "4@0 4@1 0@2 0@3")
        self.assertEqual(entry("if(sectionLength != 4, { flow(fill, 2) }, { jump(fill) })"), "4@0 4@1 4@2 4@3")
        self.assertEqual(entry("if(true, { play(a) })"), "9@0 8@1 0@2 0@3")
        with self.assertRaisesRegex(Error, "at section entry"):
            entry("if(true, { note(0) })")

    def test_mistakes(self):
        for cell, message in (
                ("if(t > 2, note(0))", "if needs its instructions in curly brackets"),
                ("if(t > 2)", "if is missing an instruction in curly brackets"),
                ("if(1, { note(0) })", "Expected a question"),
                ("if(t > 2, { note(0, nonsense: 3) })", "no setting called nonsense"),
                ("if(t > 2, { rest(1) }, { note(0, nonsense: 3) })", "no setting called nonsense"),
                ("note(if(t > 2, { 1 }, { 2 }))", "if is an instruction, so it can't be used as a value"),
                ("if: note(0)", "if already means something")):
            with self.subTest(cell), self.assertRaises((Error, AssertionError)) as caught:
                notes({(0, 0): cell})
            self.assertIn(message, str(caught.exception))

    def test_the_grid_label(self):
        self.assertEqual(notation(parse("if(t % 4 == 0, { note(7) })"))[:2], ("If", "((t % 4) == 0)"))


if __name__ == "__main__":
    unittest.main()
