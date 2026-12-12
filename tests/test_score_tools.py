import unittest
from boustro.files import new_project
from boustro.core import Engine


class PlayheadControls(unittest.TestCase):
    def test_duplicate_uses_authored_settings_and_fresh_state(self):
        e = new_project()
        e.edit([(2, 1, "wait(1/4)")])
        source = e.add_head(2, 1, "left", "main", "glass", False)
        e.advance()
        source.locals["v"] = 12
        copy = e.duplicate_head(source.id)
        self.assertNotEqual(source.x, copy.x)
        self.assertEqual(
            (
                copy.x,
                copy.y,
                copy.direction,
                copy.sequence,
                copy.binding,
                copy.audible,
                copy.due,
            ),
            (2, 1, "left", "main", "glass", False, e.now),
        )
        self.assertEqual(copy.locals, {})
        self.assertEqual(source.locals, {"v": 12})
        self.assertNotEqual(copy.id, source.id)
        e.edit_head(copy.id, 0, 0, "up", "main", "glass", True)
        reopened = Engine(e.project)
        self.assertEqual(reopened.heads[source.id].x, 2)
        self.assertEqual(reopened.heads[copy.id].x, 0)

    def test_remove_preserves_peer_and_recorded_history(self):
        e = new_project()
        peer = e.heads[0]
        target = e.duplicate_head(0)
        events = e.advance()
        for event in events:
            e.queue.append((event.beat + 2, event.identity, event))
            e.voices[event.identity] = event
        history = list(e.history)
        e.remove_head(target.id)
        self.assertEqual(list(e.history), history)
        self.assertEqual(e.heads, {0: peer})
        self.assertEqual([item[2].lane[0] for item in e.queue], [peer.id])
        self.assertEqual({v.lane[0] for v in e.voices.values()}, {peer.id})
        self.assertEqual(list(Engine(e.project).heads), [peer.id])
        self.assertGreater(e.duplicate_head(0).id, target.id)

    def test_duplicate_at_capacity_preserves_score(self):
        e = new_project()
        while len(e.heads) < 64:
            e.duplicate_head(0)
        with self.assertRaisesRegex(ValueError, "playhead limit"):
            e.duplicate_head(0)
        self.assertEqual(len(e.project["playheads"]), 64)

    def test_edit_restarts_only_selected_head(self):
        e = new_project()
        peer = e.heads[0]
        target = e.add_head(0, 0, "right", "main", "glass", True)
        events = e.advance()
        for event in events:
            e.queue.append((event.beat + 2, event.identity, event))
            e.voices[event.identity] = event
        with self.assertRaises(ValueError):
            e.edit_head(target.id, -1, 0, "up", "main", "glass", False)
        self.assertIs(e.heads[target.id], target)
        self.assertEqual(len(e.queue), 2)
        state = (peer.x, peer.y, peer.due, peer.rng.getstate())
        updated = e.edit_head(target.id, 2, 1, "up", "main", "glass", False)
        self.assertEqual(updated.due, e.now)
        self.assertIs(e.heads[0], peer)
        self.assertEqual(state, (peer.x, peer.y, peer.due, peer.rng.getstate()))
        self.assertEqual([v.lane[0] for _, _, v in e.queue], [peer.id])
        self.assertEqual({v.lane[0] for v in e.voices.values()}, {peer.id})
        fresh = Engine(e.project).heads[target.id]
        self.assertEqual(
            (fresh.x, fresh.y, fresh.direction, fresh.audible), (2, 1, "up", False)
        )

    def test_silent_writer_and_roundtrip(self):
        e = new_project()
        e.edit([(0, 1, r"cell(0,0).set(\degree, 5)"), (1, 1, "note(7)")])
        h = e.add_head(0, 1, "right", "main", "glass", False)
        events = e.advance()
        self.assertEqual(
            [(v.degree, v.audible) for v in events], [(0, True), (7, False)]
        )
        self.assertEqual(e.advance()[0].degree, 5)
        fresh = Engine(e.project)
        self.assertEqual(
            (fresh.heads[h.id].x, fresh.heads[h.id].y, fresh.heads[h.id].audible),
            (0, 1, False),
        )
        with self.assertRaises(ValueError):
            e.add_head(-1, 0, "left", "main", "glass", True)
        self.assertEqual(len(e.heads), 2)


class SequenceCreation(unittest.TestCase):
    def test_create_frame_over_existing_score(self):
        e = new_project()
        cells = dict(e.grid)
        frame = e.rect(1, 1, 3, 2)
        e.name_region("motif", frame)
        e.create_sequence("verse", frame)
        for invalid in ("verse", "motif", "beat", "two words"):
            with self.assertRaises(ValueError):
                e.create_sequence(invalid, frame)
        self.assertEqual(e.heads[0].sequence, "main")
        self.assertEqual(e.grid, cells)
        e.assign_head(0, "verse")
        restored = Engine(e.project)
        self.assertEqual(restored.frames[restored.heads[0].sequence], frame)
        self.assertEqual(set(restored.frames), {"main", "verse"})


class NamedRegions(unittest.TestCase):
    def test_redefine_updates_references_and_rejects_invalid_bounds(self):
        from boustro.core import Rect
        from boustro.syntax import parse

        e = new_project()
        before = e.rect(0, 0, 1, 1)
        after = e.rect(1, 1, 3, 2)
        e.name_region("motif", before)
        e.name_region("other", before)
        e.redefine_region("motif", after)
        with self.assertRaises(ValueError):
            e.redefine_region("motif", Rect(e.w, 0, 1, 1))
        for engine in (e, Engine(e.project)):
            self.assertEqual(engine.eval(parse("motif"), engine.heads[0]), after)
            self.assertEqual(engine.regions["other"], before)

    def test_reference_and_roundtrip(self):
        from boustro.syntax import parse

        e = new_project()
        r = e.rect(1, 1, 3, 2)
        e.name_region("motif", r)
        restored = Engine(e.project)
        self.assertEqual(restored.eval(parse("motif"), restored.heads[0]), r)
        self.assertEqual(
            restored.eval(parse("motif.duplicate()"), restored.heads[0]).w, 3
        )
        for invalid in ("motif", "main", "beat", "v", "two words"):
            with self.assertRaises(ValueError):
                e.name_region(invalid, r)


class Instruments(unittest.TestCase):
    def test_import_map_audition_and_portable_save(self):
        import tempfile
        from pathlib import Path
        from boustro.files import EXAMPLES, save_project_folder, load
        from boustro.instruments import controls, imported_binding

        e = new_project()
        path = EXAMPLES / "synthdefs/boustroTone.scsyndef"
        name, params = controls(path)
        self.assertEqual(
            (name, set(params)), ("boustroTone", {"freq", "gate", "amp", "out"})
        )
        b = imported_binding(
            e, path, "lead", "freq", "midi", "gated", "gate", "level=amp"
        )
        e = Engine(dict(e.project, bindings=[*e.project["bindings"], b]))
        event = e.event(e.heads[0], "lead", 60, {"level": 1})
        self.assertEqual(dict(event.controls)["level"], 1)
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "Band.boustro"
            save_project_folder(folder, e.project, EXAMPLES)
            target = load(folder / "project.json").bindings["lead"]["file"]
            self.assertEqual((folder / target).read_bytes(), path.read_bytes())


class PhrasePreview(unittest.TestCase):
    def test_completed_window_mirror_and_source_state(self):
        from boustro.audition import capture_head, phrase_events
        from boustro.files import EXAMPLES, load

        e = load(EXAMPLES / "melody.json")
        h = e.heads[0]
        h.audible = False
        with self.assertRaises(ValueError):
            capture_head(e, 0, 0, 4, e.tick)
        while e.now < 4:
            e.advance()
        before = (h.x, h.y, h.due, h.rng.getstate(), e.counter)
        p = capture_head(e, 0, 0, 4, e.tick)
        original = phrase_events(p)
        mirror = phrase_events(p, True)
        self.assertEqual([v.degree for v in original], list(range(8)) * 2)
        self.assertEqual(
            [v.degree for v in mirror], [v.degree for v in reversed(original)]
        )
        self.assertEqual([v.beat for v in mirror], [v.beat for v in original])
        self.assertTrue(all(v.audible for v in mirror))
        self.assertEqual(before, (h.x, h.y, h.due, h.rng.getstate(), e.counter))


class CapturedProject(unittest.TestCase):
    def test_portable_loop_matches_two_cycles(self):
        import tempfile
        from fractions import Fraction as F
        from pathlib import Path
        from boustro.audition import phrase_events
        from boustro.files import captured_project, save_project_folder, load, EXAMPLES

        e = new_project()
        e.add_head(0, 1, "right", "main", "glass", False)
        e.edit(
            [
                (0, 0, "note([0,2],step:1/3,hold:2,amp:0.15)"),
                (0, 1, "wait(1/2)"),
                (1, 1, "note(5)"),
            ]
        )
        while e.now < 1:
            e.advance()
        phrase = e.capture(dict(source="main", start=0, end=1, column=F(1, 4)))
        expected = phrase_events(phrase)
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "Phrase.boustro"
            save_project_folder(folder, captured_project(e, phrase), EXAMPLES)
            replay = load(folder / "project.json")
            self.assertTrue((folder / replay.bindings["glass"]["file"]).is_file())
            actual = []
            while replay.next_due() < 2:
                actual.extend(replay.advance())

        def signature(event, cycle):
            return (
                cycle + event.beat,
                event.lane,
                event.degree,
                event.hold,
                event.controls,
                event.binding,
                event.audible,
            )

        self.assertEqual(
            [signature(v, 0) for v in actual],
            [signature(v, i) for i in range(2) for v in expected],
        )
