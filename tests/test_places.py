"""Names for cells, written in front of an instruction as in fill: note(4)."""

import json
import tempfile
import unittest
from pathlib import Path

from boustro.core import Engine, Rect
from boustro.files import EXAMPLES, authored_for_save, load, restart, snapshot, write
from boustro.history import EditHistory
from boustro.places import addresses, check_rename, entry_owners, mentions, replaced, rewritten
from boustro.syntax import Error, parse, source, split_name
from tests.test_guide import heard, play, score

ROW = {(0, 0): "note(0, step: 1)", (1, 0): "flow(fill, 2)",
       (0, 2): "fill: note(4, step: 1/2)", (1, 2): "note(5, step: 1/2)"}
HEARD = "0@0 4@1 5@3/2 4@2 5@5/2 0@3"


def notes(cells, beats=4, **options):
    return heard(play(score(cells, options), beats)[1])


def advance(engine, beats):
    events = []
    while (due := engine.next_due()) is not None and due < beats:
        events += [e for e in engine.advance() if hasattr(e, "degree")]
    errors = [h.error for h in engine.heads.values() if h.error]
    if errors:
        raise AssertionError(errors[0])
    return heard(events)


class Places(unittest.TestCase):
    def test_flow_starts_at_a_named_cell(self):
        for flow in ("flow(fill, 2)", "flow(fill, \\right, 2)", "flow(from: fill, beats: 2)", "flow(fill, beats: 2)",
                     "flow(world.cell(0, 2), 2)", "flow(fill, 1 + 1)", "flow(fill, 2, curve: \\linear)"):
            self.assertEqual(notes({**ROW, (1, 0): flow}), HEARD, flow)
        self.assertEqual(notes({**ROW, (1, 0): "flow(\\down, 2)", (1, 1): "note(9, step: 2)"}), "0@0 9@1 0@3")

    def test_an_arrow_can_choose_the_direction(self):
        cells = {(0, 0): "flow(back, 2)", (3, 2): "back: <", (2, 2): "note(2, step: 1)", (1, 2): "note(1, step: 1)"}
        self.assertEqual(notes(cells, 2), "2@0 1@1")
        cells[0, 0], cells[3, 2], cells[3, 3] = "flow(back, \\down, 2)", "back:", "note(3, step: 2)"
        self.assertEqual(notes(cells, 2), "3@0")

    def test_a_named_cell_can_be_rewritten_and_keeps_its_name(self):
        for change, pitch in (("fill.set(\\degree, 7)", 7), ("fill.replace({ note(8, step: 1/2) })", 8),
                              ("fill.transpose(12)", 4)):
            project = score({**ROW, (0, 0): change, (1, 0): "flow(fill, 1/2)", (2, 0): "stop()"}, {})
            engine, events = play(project, 1)
            self.assertEqual((events[0].degree, events[0].semitones), (pitch, 12 if "transpose" in change else 0))
            self.assertEqual(engine.places, {"fill": (0, 2)})
            self.assertTrue(engine.cell_text((0, 2)).startswith("fill: "))

    def test_a_variable_with_the_same_name_wins(self):
        self.assertEqual(notes({(0, 0): "fill = 3", (1, 0): "note(fill, step: 1)", (0, 2): "fill: note(4)"}, 1), "3@0")

    def test_section_entries_use_names(self):
        project = score({(0, 0): "rest(1)", (0, 2): "fill: note(4, step: 1)"}, {})
        project["song"] = {"beatsPerBar": 4, "scenes": {"A": [0]}, "timeline": [{"scene": "A", "beats": 4}],
                           "entryCells": {"A": {"0": "flow(fill, sectionLength)"}}}
        self.assertEqual(heard(play(project, 4)[1]), "4@0 4@1 4@2 4@3")

    def test_mistakes(self):
        for cells, message in (
                ({(0, 0): "a: note(0)", (1, 0): "a: note(1)"}, "Two cells are named a"),
                ({(0, 0): "note: note(0)"}, "note already means something"),
                ({(0, 0): "left: note(0)"}, "left already means something"),
                ({(0, 0): "t: note(0)"}, "t already means something"),
                ({(0, 0): "a: def b = steps([0], step: 1)", (1, 0): "rest(1)"}, "def cell can't be named"),
                ({(0, 0): "b: note(0)", (1, 0): "def b = steps([0], step: 1)"}, "b is already the name of a phrase"),
                ({(0, 0): "main: note(0)"}, "main is already the name of a sequence"),
                ({**ROW, (1, 0): "flow(fil, 2)"}, "There's no place called fil. Did you mean fill?"),
                ({(0, 0): "flow(chorus, 2)"}, "Name a cell by writing chorus: in front of it")):
            with self.subTest(cells), self.assertRaises((Error, AssertionError)) as caught:
                play(score(cells, {}), 3)
            self.assertIn(message, str(caught.exception))
        with self.assertRaisesRegex(Error, "Only a cell in the grid"):
            parse("fill: play(a)", entry=True)


class EditingPlaces(unittest.TestCase):
    def setUp(self):
        self.engine = Engine(score(ROW, {}))

    def test_moving_the_text_moves_the_place(self):
        self.engine.edit([(0, 2, ""), (1, 2, ""), (0, 3, "fill: note(4, step: 1/2)"), (1, 3, "note(5, step: 1/2)")])
        self.assertEqual(advance(self.engine, 4), HEARD)
        self.assertEqual(self.engine.places, {"fill": (0, 3)})

    def test_a_name_can_leave_and_come_back(self):
        self.engine.edit([(0, 2, ""), (1, 2, "")])
        self.engine.edit([(0, 3, "fill: note(9, step: 1)")])
        self.assertEqual(advance(self.engine, 3), "0@0 9@1 9@2")

    def test_a_missing_place_stops_only_when_reached(self):
        self.engine.edit([(0, 2, "note(4)")])
        with self.assertRaisesRegex(AssertionError, "There's no place called fill"):
            advance(self.engine, 4)

    def test_names_stay_unique_among_waiting_edits(self):
        with self.assertRaisesRegex(Error, "already names the cell"):
            self.engine.edit([(5, 3, "fill: note(1)")])
        self.engine.edit([(5, 3, "other: note(1)")], 2)
        with self.assertRaisesRegex(Error, "other already names"):
            self.engine.edit([(6, 3, "other: note(1)")], 3)
        with self.assertRaisesRegex(Error, "other already names"):
            self.engine.edit([(6, 3, "other: note(1)")], 1)
        with self.assertRaisesRegex(Error, "already the name of a phrase"):
            self.engine.edit([(7, 3, "def fill = steps([0], step: 1)")])
        self.assertEqual(len(self.engine.edits), 1)

    def test_undo_restores_the_name(self):
        history = EditHistory(self.engine)
        history.submit([(0, 2, "note(1, step: 1/2)")], 0)
        self.engine.advance()
        self.assertEqual(self.engine.places, {})
        history.reverse(False, self.engine.now)
        while self.engine.edits:
            self.engine.advance()
        self.assertEqual(self.engine.places, {"fill": (0, 2)})

    def test_areas_and_sizes_respect_places(self):
        with self.assertRaisesRegex(ValueError, "already in use"):
            self.engine.name_region("fill", Rect(0, 0, 1, 1))
        engine = Engine(score({(0, 0): "note(0)", (7, 3): "end:"}, {}))
        with self.assertRaisesRegex(ValueError, r"\(7, 3\) would be outside"):
            engine.resize_grid(4, 4)

    def test_a_copied_sequence_leaves_names_with_the_original(self):
        engine = Engine(score(ROW, {"sequences": {"tail": [0, 2, 2, 1]}}))
        engine.instantiate("copy", "tail", 4, 3)
        self.assertEqual(engine.places, {"fill": (0, 2)})
        self.assertEqual(engine.cell_text((4, 3)), "note(4, step: (1 / 2))")
        Engine(engine.project)

    def test_a_flow_without_a_length_plays_the_passage_once(self):
        once = "0@0 4@1 5@3/2 0@2 4@3 5@7/2"
        for flow in ("flow(fill)", "flow(fill, \\right)", "flow(from: fill)", "flow(world.cell(0, 2))"):
            self.assertEqual(notes({**ROW, (1, 0): flow}), once, flow)
            self.assertEqual(source(parse(flow)), source(parse(source(parse(flow)))))
        # A cell limit or stop() ends it sooner, and an empty place is passed over.
        short = "0@0 4@1 0@3/2 4@5/2 0@3"
        self.assertEqual(notes({**ROW, (1, 0): "flow(fill, cells: 1)"}), short)
        self.assertEqual(notes({**ROW, (1, 2): "stop()"}), "0@0 4@1 0@3")
        self.assertEqual(notes({**ROW, (1, 0): "flow(fill)", (1, 2): "stop()"}), short)
        self.assertEqual(notes({(0, 0): "note(0, step: 1)", (1, 0): "flow(gap)", (3, 3): "gap:"}), "0@0 0@1 0@2 0@3")
        self.assertEqual(notes({(0, 0): "note(0, step: 1)", (1, 0): "flow(\\down)", (1, 1): "note(9, step: 1)"}), "0@0 9@1 0@2 9@3")

    def test_a_full_row_is_played_once(self):
        row = {(x, 2): f"note({x + 1}, step: 1/4)" for x in range(8)}
        row[0, 2] = "lap: " + row[0, 2]
        self.assertEqual(notes({(0, 0): "note(0, step: 1)", (1, 0): "flow(lap)", **row}, 3),
                         "0@0 1@1 2@5/4 3@3/2 4@7/4 5@2 6@9/4 7@5/2 8@11/4")

    def test_flows_without_a_length_nest_and_obey_an_outer_length(self):
        inner = {(0, 0): "flow(a)", (0, 1): "a: note(1, step: 1)", (1, 1): "flow(b)", (2, 1): "note(2, step: 1)",
                 (0, 3): "b: note(7, step: 1/2)"}
        self.assertEqual(notes(inner, 5), "1@0 7@1 2@3/2 1@5/2 7@7/2 2@4")
        timed = {(0, 0): "flow(a, 3/2)", (1, 0): "note(0, step: 1)", (0, 1): "a: flow(b)",
                 (0, 3): "b: note(7, step: 1)", (1, 3): "note(8, step: 1)"}
        self.assertEqual(notes(timed, 5), "7@0 8@1 0@3/2 7@5/2 8@7/2 0@4")

    def test_a_flow_without_a_length_as_a_section_entry_and_after_reopening(self):
        project = score({(0, 0): "note(0, step: 1)", (0, 2): "fill: note(4, step: 1)", (1, 2): "note(5, step: 1)"}, {})
        project["song"] = {"beatsPerBar": 4, "scenes": {"A": [0]}, "timeline": [{"scene": "A", "beats": 4}],
                           "entryCells": {"A": {"0": "flow(fill)"}}}
        self.assertEqual(heard(play(project, 4)[1]), "4@0 5@1 0@2 0@3")
        engine = Engine(score({**ROW, (1, 0): "flow(fill)"}, {}))
        first = advance(engine, 3 / 2)
        with tempfile.TemporaryDirectory() as temp:
            write(Path(temp) / "saved.json", snapshot(engine))
            copy = load(Path(temp) / "saved.json")
        self.assertTrue(copy.heads[0].flow_returns[-1].open)
        self.assertEqual(first + " " + advance(copy, 4), "0@0 4@1 5@3/2 0@2 4@3 5@7/2")

    def test_a_curve_needs_a_length(self):
        with self.assertRaisesRegex(Exception, "A curve needs a length"):
            notes({**ROW, (1, 0): "flow(fill, curve: \\accelerate)"})
        with self.assertRaisesRegex(Error, "splitFlow is missing"):
            parse("splitFlow([\\left, \\right])")

    def test_jump_moves_the_playhead_for_good(self):
        stay = "0@0 4@1 5@3/2 4@2 5@5/2 4@3 5@7/2"
        for jump in ("jump(fill)", "jump(to: fill)", "jump(world.cell(0, 2))", "jump(fill, \\right)"):
            self.assertEqual(notes({**ROW, (1, 0): jump}), stay, jump)
            self.assertEqual(source(parse(jump)), source(parse(source(parse(jump)))))
        down = {(0, 0): "jump(col, \\down)", (3, 1): "col: note(1, step: 1)", (3, 2): "note(2, step: 1)"}
        self.assertEqual(notes(down), "1@0 2@1 1@2 2@3")
        # Inside a flow the jump moves the detour, and the return still comes on time.
        self.assertEqual(notes({**ROW, (1, 2): "jump(top)", (4, 3): "top: note(9, step: 1/2)"}, 5),
                         "0@0 4@1 9@3/2 9@2 9@5/2 0@3 4@4 9@9/2")

    def test_jump_as_a_section_entry(self):
        project = score({(0, 0): "note(0, step: 1)", (0, 2): "fill: note(4, step: 1)"}, {})
        project["song"] = {"beatsPerBar": 4, "scenes": {"A": [0], "B": [0]},
                           "timeline": [{"scene": "A", "beats": 2}, {"scene": "B", "beats": 2}],
                           "entryCells": {"B": {"0": "jump(fill)"}}}
        self.assertEqual(heard(play(project, 4)[1]), "0@0 0@1 4@2 4@3")

    def test_jump_mistakes(self):
        for cells, message in (
                ({**ROW, (1, 0): "jump(fil)"}, "There's no place called fil. Did you mean fill?"),
                ({**ROW, (1, 0): "jump(3)"}, "jump needs a place to go, such as jump(fill)"),
                ({**ROW, (1, 0): "jump(fill, \\diagonal)"}, "Choose \\left, \\right, \\up or \\down"),
                ({(0, 0): "a: jump(b)", (0, 2): "b: jump(a)"}, "went round without reaching a note"),
                ({(0, 0): "jump: note(0)"}, "jump already means something")):
            with self.subTest(cells), self.assertRaises((Error, AssertionError)) as caught:
                play(score(cells, {}), 3)
            self.assertIn(message, str(caught.exception))

    def test_saving_and_reopening(self):
        self.engine.edit([(5, 3, "later: note(1)")], 2)
        saved = authored_for_save(self.engine)
        self.assertEqual(Engine(saved).places, {"fill": (0, 2), "later": (5, 3)})
        self.assertEqual(restart(self.engine).places, {"fill": (0, 2)})
        first = advance(self.engine, 2)
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "saved.json"
            write(path, snapshot(self.engine))
            copy = load(path)
        self.assertEqual(copy.places, self.engine.places)
        self.assertEqual(first + " " + advance(copy, 4), HEARD)
        self.assertEqual(copy.places, {"fill": (0, 2), "later": (5, 3)})


class NamedExamples(unittest.TestCase):
    def test_an_example_plays_the_same_with_addresses(self):
        for file in ("copper-return.json", "showcases/compass-rose.json"):
            project = json.loads((EXAMPLES / file).read_text())
            changed = json.loads(json.dumps(project))
            places = Engine(project).places
            self.assertTrue(places)
            for name, pos in places.items():
                def addressed(text):
                    text = split_name(text)[1] if split_name(text)[0] == name else text
                    return replaced(text, mentions(text, name), f"world.cell({pos[0]}, {pos[1]})")
                for cell in changed["cells"]:
                    cell["source"] = addressed(cell["source"])
                for owner, key in entry_owners(changed.get("song", {})):
                    owner[key] = addressed(owner[key])
            self.assertEqual(Engine(changed).places, {})
            self.assertEqual(list(map(repr, play(changed, 64)[1])), list(map(repr, play(project, 64)[1])), file)


class ChangingText(unittest.TestCase):
    def test_mentions_skip_other_uses_of_the_word(self):
        text = r"flow(amp, 2, amp: 1); x.amp; note(0, instrument: \amp); [amp]"
        self.assertEqual([text[a:b] + text[b] for a, b in mentions(text, "amp")], ["amp,", "amp]"])

    def test_addresses_match_whole_coordinates(self):
        text = "flow(world.cell( 0,2 ), 1); world.cell(0, 21); cell(0, 2)"
        self.assertEqual([text[a:b] for a, b in addresses(text, (0, 2))], ["world.cell( 0,2 )"])

    def test_naming_and_renaming_keep_the_rest_of_the_text(self):
        project = {"cells": [{"x": 0, "y": 0, "source": "flow( world.cell(0,2),  2 )"},
                             {"x": 0, "y": 2, "source": "note( 4 )"}],
                   "song": {"entryCells": {"A": {"0": "gain(-3);  flow(world.cell(0, 2), 4)"}}, "timeline": []}}
        edits, song, uses = rewritten(project, lambda t: addresses(t, (0, 2)), "fill", at=(0, 2))
        self.assertEqual(edits, [(0, 0, "flow( fill,  2 )"), (0, 2, "fill: note( 4 )")])
        self.assertEqual((song["entryCells"]["A"]["0"], uses), ("gain(-3);  flow(fill, 4)", 2))
        self.assertIn("world.cell", project["song"]["entryCells"]["A"]["0"])

    def test_a_variable_with_the_same_name_blocks_renaming(self):
        project = {"cells": [{"x": 0, "y": 0, "source": "fill = 3"}, {"x": 1, "y": 0, "source": "fill: note(4)"}]}
        with self.assertRaisesRegex(Error, "also a variable"):
            check_rename(project, "fill", "verse")
        with self.assertRaisesRegex(Error, "letters, digits"):
            check_rename(project, "fill", "two words")


if __name__ == "__main__":
    unittest.main()
