import tempfile
import unittest
from fractions import Fraction as F
from pathlib import Path

from boustro.arranger import arrangement
from boustro.core import Engine
from boustro.files import EXAMPLES, engine_at_section, load, new_project, snapshot, write
from boustro.render import Score
from boustro.server import decode
from boustro.syntax import parse


class SongTimeline(unittest.TestCase):
    def test_section_clocks_reset_at_each_occurrence(self):
        project = new_project().project
        project["cells"] = [dict(x=0, y=0, source="note(0, amp:sectionBeat, hold:sectionProgress, step:1/3)")]
        project["song"] = arrangement(1, "A = 0", "A = 2/3\nA = 1", {0})
        project["song"]["entryCells"] = {"A": {"0": "entry = [sectionBeat, sectionLength, sectionProgress]"}}
        engine = Engine(project)
        values = []
        while engine.next_due() is not None:
            for event in engine.advance():
                values.append((event.beat, dict(event.controls)["amp"], event.hold, engine.heads[0].locals["entry"]))
            self.assertFalse(engine.heads[0].error)
        short, long = (0, F(2, 3), 0), (0, 1, 0)
        self.assertEqual(values, [
            (0, 0, 0, short), (F(1, 3), F(1, 3), F(1, 2), short),
            (F(2, 3), 0, 0, long), (1, F(1, 3), F(1, 3), long),
            (F(4, 3), F(2, 3), F(2, 3), long),
        ])

    def test_section_clocks_are_read_only_and_require_a_section(self):
        engine = new_project()
        for name in ("sectionBeat", "sectionLength", "sectionProgress"):
            with self.subTest(name=name):
                with self.assertRaisesRegex(ValueError, "reserved variable"):
                    parse(name + " = 2")
                with self.assertRaisesRegex(ValueError, "active arrangement section"):
                    engine.eval(parse(name), engine.heads[0])

    def test_copper_pressure_rises_at_two_rates(self):
        full = load(EXAMPLES / "copper-return.json")
        for index, length in ((4, 16), (6, 48)):
            jump = engine_at_section(full, index)
            start, end = jump.song.starts[index:index + 2]
            self.assertEqual(end - start, length)
            while full.next_due() < start:
                full.advance()
            events = []
            while full.next_due() < end:
                batch = full.advance()
                self.assertEqual(jump.advance(), batch)
                events.extend(batch)
            flare = [v for v in events if v.sequence == "flare" and v.degree == 60]
            self.assertEqual(flare[0].beat, start)
            self.assertEqual(flare[1].beat, start + 8)
            self.assertEqual(dict(flare[0].controls)["cutoff"], 650)
            self.assertEqual(dict(flare[1].controls)["cutoff"], 650 + F(2200 * 8, length))
            slides = [v for v in events if v.sequence == "coil" and dict(v.controls)["slide"]]
            self.assertTrue(slides)
            self.assertEqual({dict(v.controls)["slide"] for v in slides}, {F(length, 160)})

    def test_section_start_matches_continuous_performance(self):
        for demo, scene in (("copper-return", "Pressure"),
                            ("copper-return-phrase-answers", "Afterimage"),
                            ("shear-register", "Latch")):
            with self.subTest(demo=demo):
                reference = load(EXAMPLES / (demo + ".json"))
                index = max(i for i, name in enumerate(reference.song.names) if name == scene)
                start, end = reference.song.starts[index:index + 2]
                while reference.next_due() < start:
                    reference.advance()
                cue = engine_at_section(reference, index)
                self.assertEqual(cue.now, start)
                self.assertEqual(cue.next_due(), start)
                self.assertEqual(cue.history, reference.history)
                first_bar = []
                while reference.next_due() < end:
                    events = cue.advance()
                    self.assertEqual(events, reference.advance())
                    if cue.now < start + cue.song.meter:
                        first_bar.extend(events)
                self.assertEqual(cue.grid, reference.grid)
                if scene == "Afterimage":
                    self.assertEqual(sum(v.sequence == "answer" for v in first_bar), 6)

    def test_section_start_includes_queued_author_edits(self):
        engine = load(EXAMPLES / "acid-song.json")
        engine.edit([(0, 0, "note(51)")], 4)
        cue = engine_at_section(engine, 0)
        self.assertEqual(next(c["source"] for c in cue.project["cells"]
                              if (c["x"], c["y"]) == (0, 0)), "note(51)")
        self.assertFalse(cue.edits)
        self.assertTrue(engine.edits)

    def test_acid_arrangement(self):
        e = load(EXAMPLES / "acid-song.json")
        events = []
        while e.next_due() is not None:
            events.extend(e.advance())
        self.assertEqual(e.song.starts, [0, 32, 64, 80, 144, 160])
        self.assertEqual(e.now, 160)
        self.assertTrue(all(v.beat < 160 for v in events))
        self.assertEqual({v.binding for v in events if v.beat < 32}, {"kick309", "hat"})
        self.assertFalse(
            any(v.binding == "kick309" and 64 <= v.beat < 80 for v in events)
        )
        self.assertTrue(any(v.binding == "kick309" and v.beat == 80 for v in events))
        self.assertFalse(e.voices or e.queue)

    def test_continue_phase_restart_and_restore_snapshot(self):
        project = new_project().project
        project["playheads"].append(dict(project["playheads"][0], id=1))
        project["cells"] = [
            dict(x=0, y=0, source="n = t"),
            dict(x=1, y=0, source="note(n,step:2/3,hold:3)"),
        ]
        project["song"] = arrangement(
            1, "Solo = 0\nDuo = 0 1", "Duo = 1\nSolo = 1\nDuo = 1", {0, 1}
        )
        e = Engine(project)
        while e.next_due() <= 1:
            e.advance()
        self.assertTrue(all(v.lane[0] == 0 for v in e.voices.values()))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "snapshot.json"
            write(path, snapshot(e))
            restored = load(path)
        events = []
        while e.next_due() is not None:
            batch = e.advance()
            self.assertEqual(restored.advance(), batch)
            events.extend(batch)
        self.assertEqual(
            [v.beat for v in events if v.lane == (0,)], [F(4, 3), 2, F(8, 3)]
        )
        self.assertEqual([v.beat for v in events if v.lane == (1,)], [2, F(8, 3)])
        self.assertFalse(e.voices or e.queue)

    def test_programmed_scene_entry(self):
        project = new_project().project
        project["song"] = arrangement(1, "A = 0\nB = 0", "A = 1\nB = 1\nA = 1", {0})
        project["song"]["entryCells"] = {"A": {"0": "set(step: 1/2)"},
                                         "B": {"0": "set(step: 1/4)"}}
        engine = Engine(project)
        beats = []
        while engine.next_due() is not None:
            beats.extend(event.beat for event in engine.advance())
        self.assertEqual(beats, [0, F(1, 2), 1, F(5, 4), F(3, 2), F(7, 4), 2, F(5, 2)])
        project["song"]["entryCells"]["A"]["0"] = "note(0)"
        with self.assertRaisesRegex(ValueError, "section entry"):
            Engine(project)

    def test_copper_pressure_override_is_local(self):
        e = load(EXAMPLES / "copper-return.json")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "project.json"
            write(path, e.project)
            actual = load(path)
        second = 6
        self.assertEqual(actual.song.names[second], "Pressure")
        start, end = actual.song.starts[second:second + 2]
        del e.project["song"]["timeline"][second]["overrides"]
        shared = Engine(e.project)
        differences = []
        while actual.next_due() is not None:
            self.assertEqual(actual.next_due(), shared.next_due())
            events, baseline = actual.advance(), shared.advance()
            self.assertEqual(len(events), len(baseline))
            for event, ref in zip(events, baseline):
                if event != ref:
                    differences.append(event.beat)
                    self.assertEqual(event.lane, (8,))
                    self.assertTrue(start <= event.beat < end)
            self.assertFalse(any(h.error for h in actual.heads.values()))
        self.assertTrue(differences)

    def test_occurrence_membership_and_blank_instruction(self):
        project = new_project().project
        data = arrangement(1, "A = 0", 'A = 1\nA = 1 | {"0":{"enabled":false,"source":""}}\nA = 1', {0})
        data["entryCells"] = {"A": {"0": "set(step: 1/2)"}}
        data["timeline"][2]["overrides"] = {"0": {"enabled": True, "source": ""}}
        project["song"] = data
        e = Engine(project)
        beats = []
        while e.next_due() is not None:
            beats.extend(event.beat for event in e.advance())
        self.assertEqual(beats, [0, F(1, 2), 2, F(9, 4), F(5, 2), F(11, 4)])

    def test_owner_release_before_new_onsets(self):
        e = new_project()
        other = e.duplicate_head(0)
        score = Score(e)
        score.commands(0, e.advance())
        first, second = sorted(score.releases)
        messages = [decode(m) for m in score.commands(F(1, 8), [], {0})]
        self.assertEqual(messages, [("/n_set", [first[1], "gate", 0])])
        self.assertEqual(score.releases, [second])
        self.assertEqual(second[-1], other.id)

    def test_editor_duration_and_invalid_parts(self):
        self.assertEqual(
            arrangement(3, "A = 0", "A = 1/2\nA = 2", {0})["timeline"][0]["beats"],
            "3/2",
        )
        for scenes, timeline in [
            ("A = 9", "A = 1"),
            ("A = 0", "B = 1"),
            ("A = 0", "A = 0"),
        ]:
            with self.assertRaises(ValueError):
                arrangement(4, scenes, timeline, {0})
