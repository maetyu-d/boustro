"""Starting a piece: Add Part, the starters and Make Song from Grid."""

import copy
import tempfile
import unittest
from pathlib import Path

from boustro.catalogue import GROUPS
from boustro.core import Engine, F
from boustro.files import EXAMPLES, authored_for_save, load, new_project, save_project_folder
from boustro.form import section_parts, song_from_grid
from boustro.history import EditHistory, ScoreEdit, carry_change
from boustro.instruments import standard_banks
from boustro.parts import KINDS, add_part, shared_harmony, starter_cells
from boustro.starters import STARTERS

VOICES = {name: b for bank in standard_banks(EXAMPLES).values() for name, b in bank.items()}


def with_part(project, name):
    cells = starter_cells(VOICES[name], EXAMPLES, shared_harmony(project))
    return add_part(project, VOICES[name], cells)


def heard(project, beats):
    engine, events = Engine(project), []
    while engine.next_due() is not None and engine.next_due() < beats:
        events += engine.advance()
        for head in engine.heads.values():
            if head.error:
                raise AssertionError((head.id, head.error))
    return [e for e in events if hasattr(e, "degree")]


def by_part(project, beats=32):
    parts = {}
    for e in heard(project, beats):
        parts.setdefault(e.lane[0], []).append((e.beat, e.binding, e.degree, e.semitones, e.hold))
    return parts


class Parts(unittest.TestCase):
    def test_every_standard_voice_has_a_starter_that_plays(self):
        self.assertEqual({b["synthDef"] for b in VOICES.values()} | {"boustroHotrod309"}, set(KINDS))
        for name in VOICES:
            with self.subTest(name):
                project, head, row = with_part(new_project().project, name)
                self.assertEqual((head, row, project["grid"]["width"]), (1, 1, 8))
                self.assertTrue(by_part(project)[1])

    def test_parts_take_the_next_rows_and_the_grid_grows(self):
        project = new_project().project
        for i, name in enumerate(("kick309", "snare309", "hat", "fmBass", "kick309"), 1):
            project, head, row = with_part(project, name)
            self.assertEqual((head, row), (i, i))
        self.assertEqual(project["grid"], {"width": 8, "height": 6})
        self.assertEqual([b["id"] for b in project["bindings"]], ["glass", "kick309", "snare309", "hat", "fmBass"])

    def test_a_new_part_follows_a_shared_harmony_in_its_own_register(self):
        project = new_project().project
        project["cells"] = [dict(x=0, y=0, source=r"harmony(\band, root: D3, mode: \dorian)"),
                            dict(x=1, y=0, source="note(0, step: 1)")]
        self.assertEqual(shared_harmony(project), ("band", 50))
        cells = starter_cells(VOICES["fmBass"], EXAMPLES, ("band", 50))
        self.assertEqual(cells[0], r"followHarmony(\band)")
        self.assertTrue(cells[1].startswith("note(-7,"))
        self.assertTrue(by_part(with_part(project, "fmBass")[0])[1])

    def test_adding_a_part_to_any_example_leaves_the_others_alone(self):
        for path in sorted({e.path for _, group in GROUPS for e in group}):
            with self.subTest(path):
                before = load(EXAMPLES / path).project
                after, head, row = with_part(before, "kick309")
                old, new = by_part(before, 24), by_part(after, 24)
                self.assertTrue(new.pop(head))
                self.assertEqual(new, old)

    def test_a_score_without_playheads_can_take_a_part(self):
        project = new_project().project
        project.update(playheads=[], cells=[])
        self.assertEqual(with_part(project, "hat")[1:], (0, 0))


class Undo(unittest.TestCase):
    def test_removes_only_the_part_and_keeps_later_work(self):
        source = new_project().project
        target, head, row = with_part(source, "kick309")
        later = copy.deepcopy(target)
        later["tempo"] = 99
        later["cells"].append(dict(x=3, y=0, source="note(4)"))
        undone = carry_change(later, target, source)
        self.assertEqual(undone["cells"], source["cells"] + [dict(x=3, y=0, source="note(4)")])
        self.assertEqual((undone["tempo"], undone["playheads"], undone["bindings"]),
                         (99, source["playheads"], source["bindings"]))
        again = carry_change(undone, source, target)
        self.assertEqual(by_part(again), by_part(later))

    def test_works_after_saving_moves_the_instruments(self):
        source = new_project().project
        target = with_part(source, "kick309")[0]
        with tempfile.TemporaryDirectory() as tmp:
            saved = save_project_folder(Path(tmp) / "a.boustro", copy.deepcopy(target), EXAMPLES)
        undone = carry_change(saved, target, source)
        self.assertEqual([b["id"] for b in undone["bindings"]], ["glass"])
        self.assertEqual(undone["bindings"][0]["file"], saved["bindings"][0]["file"])

    def test_refuses_when_the_part_itself_was_changed_outside_the_history(self):
        source = new_project().project
        target = with_part(source, "kick309")[0]
        later = copy.deepcopy(target)
        later["playheads"][1]["direction"] = "left"
        with self.assertRaisesRegex(ValueError, "changed too much"):
            carry_change(later, target, source)

    def test_earlier_cell_edits_stay_undoable(self):
        engine = new_project()
        history = EditHistory(engine)
        history.submit([(0, 0, "note(4)")], 0)
        source = authored_for_save(engine)
        target = with_part(source, "kick309")[0]
        following = EditHistory(Engine(target))
        following.follow(history, ScoreEdit("add", source, target))
        self.assertEqual([a.pending_id for a in following.undo], [None, None])
        following.undo.pop()
        following.reverse(False, F(0))
        self.assertEqual(authored_for_save(following.engine)["cells"][0]["source"], "note(0)")


class Starters(unittest.TestCase):
    def test_each_plays_every_part_and_becomes_a_song(self):
        for starter in STARTERS:
            with self.subTest(starter.label):
                project = starter.build().project
                self.assertLessEqual(project["grid"]["width"], 8)
                parts = by_part(project)
                self.assertEqual(set(parts), {h["id"] for h in project["playheads"]})
                song = song_from_grid(project)
                engine = Engine(song)
                self.assertEqual(engine.song.end, 28 * 4)
                heard(song, 112)

    def test_starters_have_one_key_to_change(self):
        for starter in STARTERS[1:]:
            text = [c["source"] for c in starter.build().project["cells"]]
            self.assertEqual(sum(t.startswith("harmony(") for t in text), 1)


class Form(unittest.TestCase):
    def band(self, *names):
        project = new_project().project
        for name in names:
            project = with_part(project, name)[0]
        return project

    def test_builds_from_a_thin_opening_and_drops_the_drums(self):
        opening, everyone, quiet = section_parts(self.band("kick309", "snare309", "hat", "fmBass"))
        self.assertEqual((opening, everyone, quiet), ([0, 3], [0, 1, 2, 3, 4], [0, 4]))

    def test_parts_that_steer_the_others_stay_throughout(self):
        project = self.band("kick309")
        project["cells"] += [dict(x=0, y=2, source=r"harmony(\band, D3, \dorian)"), dict(x=1, y=2, source="rest(4)")]
        project["playheads"].append(dict(id=2, sequence="main", x=0, y=2, direction="right", instrument="kick309"))
        for members in song_from_grid(project)["song"]["scenes"].values():
            self.assertIn(2, members)

    def test_lengths_and_refusals(self):
        project = self.band("kick309")
        song = song_from_grid(project, 3, [0, 4, 0, 0, F(1, 2)])["song"]
        self.assertEqual([(s["scene"], s["beats"]) for s in song["timeline"]], [("Main", "12"), ("Outro", "3/2")])
        self.assertEqual(set(song["scenes"]), {"Main", "Outro"})
        for bad in (dict(bars=[0] * 5), dict(meter=0), dict(bars=[-1, 4, 0, 0, 0])):
            with self.assertRaises(ValueError):
                song_from_grid(project, **bad)
        with self.assertRaisesRegex(ValueError, "already has"):
            song_from_grid(song_from_grid(project))

    def test_a_new_part_joins_every_section(self):
        project, head, _ = with_part(song_from_grid(self.band("kick309")), "hat")
        self.assertTrue(all(head in members for members in project["song"]["scenes"].values()))


if __name__ == "__main__":
    unittest.main()
