import json
import tempfile
import unittest
from fractions import Fraction as F
from pathlib import Path

from boustro.arranger import arrangement, entry_caption
from boustro.core import Engine, parse, source
from boustro.files import engine_at_section, load, snapshot, write
from boustro.material import WrittenPhrase
from boustro.notation import notation
from tests.test_boustro import engine
from tests.test_composition import play

FIELDS = "beat sequence lane binding degree controls hold policy audible semitones".split()


def heard(events):
    return [tuple(getattr(e, k) for k in FIELDS) for e in events]


class WrittenPhrases(unittest.TestCase):
    def same(self, phrase, *cells, setup=(), end=8):
        a = engine([*setup, *cells, "stop()"])
        b = engine([*setup, *([phrase] if isinstance(phrase, str) else phrase), "stop()"])
        self.assertEqual(heard(play(a, end)), heard(play(b, end)))

    def test_source_round_trip(self):
        for text in ("def riff = phrase([0, 36], [3/2, [43, 48], amp: 0.1, hold: 1/2], beats: 4, column: 1/2, step: 1)",
                     "p = phrase([0, t % 7], beats: 1)", "play(phrase(beats: 2))"):
            tree = parse(text)
            self.assertEqual(parse(source(tree)), tree, source(tree))

    def test_matches_notes_rests_chords_and_ratchets(self):
        self.same("play(phrase([0,0,amp:0.1], [3/2,[2,4],hold:1], [2,7,hits:3,step:1/2,amp:[0.1,0.05,0.08]], beats:4))",
                  "note(0,step:1/2,amp:0.1)", "rest(1)", "note([2,4],step:1/2,hold:1)",
                  "note(7,hits:3,step:1/2,amp:[0.1,0.05,0.08])", "rest(3/2)")

    def test_part_supplies_defaults_when_the_phrase_plays(self):
        self.same(["p = phrase([0,0], [1,2,amp:0.2], beats:2)", "set(amp:0.05, hold:3/4)", "play(p)"],
                  "note(0,step:1)", "note(2,step:1,amp:0.2)", setup=("set(amp:0.05, hold:3/4)",))
        self.same("play(phrase([0,0], [1,2,amp:0.2], beats:2, amp:0.1))",
                  "note(0,step:1,amp:0.1)", "note(2,step:1,amp:0.2)", setup=("set(amp:0.05)",))

    def test_transpose_mask_and_overlap(self):
        self.same("transpose(5,{play(phrase([0,0],[1,2],beats:2))})",
                  "transpose(5,{note(0,step:1)})", "transpose(5,{note(2,step:1)})")
        e = engine(["mask([0,1],{play(phrase([0,3],beats:1))})", "mask([0,1],{play(phrase([0,4],beats:1))})", "stop()"])
        self.assertEqual([(v.beat, v.degree) for v in play(e)], [(1, 4)])
        e = engine(["play(phrase([1/2,2,hold:4], [0,0,hold:4], beats:1))", "stop()"])
        self.assertEqual([(v.beat, v.degree, v.hold) for v in play(e)], [(0, 0, 4), (F(1, 2), 2, 4)])

    def test_name_is_project_wide_and_editable(self):
        e = engine(["play(riff)", "<"], ["def riff = phrase([0, 3], beats:1)", ""])
        self.assertEqual([v.degree for v in play(e, 2)], [3, 3])
        e.edit([(0, 1, "def riff = phrase([0, 5], beats:1)")], 2)
        self.assertEqual([v.degree for v in play(e, 4)], [5, 5])

    def test_definition_costs_no_time_and_local_names_win(self):
        e = engine(["def riff = phrase([0, 3], beats:1)", "play(riff)", "riff = phrase([0, 6], beats:1)", "play(riff)", "stop()"])
        self.assertEqual([(v.beat, v.degree) for v in play(e)], [(0, 3), (1, 6)])

    def test_voice_lanes(self):
        lanes = lambda text: {v.lane for v in play(engine(["p = phrase([0,0],[1/2,2],beats:1)", text, "stop()"]))}
        self.assertEqual(lanes("play(p)"), {(0,)})
        for change in ("mirror(axis:\\x)", "repeat(x:2)", "sliceX(start:0,end:2)", "duplicate()",
                       "randomise(target:\\pitch,seed:1)", "randomise(target:\\columns,seed:1)", "follow([4,5])"):
            with self.subTest(change):
                self.assertEqual(lanes(f"play(p.{change})"), {(0,)})
        self.assertEqual(lanes("play([p,p].interleaveX())"), {(0,)})
        self.assertEqual(lanes("play([p,p].interleaveY())"), {(0, 0), (0, 1)})

    def test_captured_phrases_keep_their_lanes(self):
        e = engine(["note(3,step:1)", "p = capture(\\main,start:0,end:1)", "play(p)",
                    "play([p,phrase([0,5],beats:1)].interleaveX(strip:4))", "stop()"])
        self.assertEqual([(v.beat, v.degree, v.lane) for v in play(e)],
                         [(0, 3, (0,)), (1, 3, (0, 0)), (2, 3, (0, 0)), (3, 5, (0, 0))])

    def test_ratchet_stops_at_phrase_end(self):
        e = engine(["play(phrase([1/2,0,hits:4,step:1],beats:1))", "stop()"])
        self.assertEqual([v.beat for v in play(e)], [F(1, 2), F(3, 4)])

    def test_errors_explain_the_problem(self):
        for text, message in {
            "phrase([0,0])": "beats:4", "phrase([0],beats:1)": "beat, pitch", "phrase([0,1,2],beats:1)": "beat, pitch",
            "phrase(0,beats:1)": "beat, pitch", "phrase([0,1],beats:1,beats:2)": "duplicate beats",
            "phrase([0,1,beats:2],beats:1)": "whole phrase", "phrase([0,1,degree:2],beats:1)": "start of a phrase event",
            "phrase(beats:1,[0,1])": "come before", "def riff = 4": "phrase", "def note = phrase(beats:1)": "reserved",
            "phrase([0,note(1)],beats:1)": "note is an instruction", "def t = phrase(beats:1)": "reserved",
        }.items():
            with self.subTest(text), self.assertRaisesRegex(ValueError, message):
                parse(text)
        for text, message in {
            "def riff = phrase([4,0],beats:4)": "outside 0 to 4", "def riff = phrase([0,t],beats:1)": "only constants",
            "def riff = phrase([0,0,stp:1],beats:1)": "stp", "p = phrase([0,0,amp:99],beats:1)": "amp",
            "p = phrase([0,0],beats:1/3)": "column", "def riff = phrase([0,0],beats:0)": "more than 0",
        }.items():
            with self.subTest(text), self.assertRaisesRegex(ValueError, message):
                engine([text])
        with self.assertRaisesRegex(ValueError, "duplicate"):
            engine(["def a = phrase(beats:1)", "def a() { note(0) }"])
        e = engine(["def riff = phrase(beats:1)", ""])
        with self.assertRaisesRegex(ValueError, "use play"):
            e.edit([(1, 0, "riff()")])

    def test_limits(self):
        many = ",".join(f"[{i}/8,{i % 7}]" for i in range(500))
        self.assertEqual(len(play(engine([f"def riff = phrase({many},beats:63)", "play(riff)", "stop()"]), 64)), 500)
        engine([f"def p{i} = phrase([0,0],beats:1)" for i in range(200)])
        with self.assertRaisesRegex(ValueError, "at most 128 functions"):
            engine([f"def f{i}(n) {{ note(n) }}" for i in range(129)])
        with self.assertRaisesRegex(ValueError, "oversized"):
            parse("[" + ",".join("1" for _ in range(300)) + "]")

    def test_snapshot_resumes_mid_phrase(self):
        for start in (0, 1, 2):
            e = engine(["p = phrase([0,0],[1,2],[2,4,hits:2,step:1],beats:3)", "play(p.repeat(x:2))", "play(riff)", "stop()"],
                       ["def riff = phrase([0,6],beats:1)", "", "", ""])
            play(e, start)
            with tempfile.TemporaryDirectory() as temp:
                path = Path(temp) / "saved.json"
                write(path, snapshot(e))
                copy = load(path)
            if start:
                self.assertIsInstance(copy.heads[0].locals["p"], WrittenPhrase)
            self.assertEqual(heard(play(copy, 9)), heard(play(e, 9)))

    def test_grid_label(self):
        self.assertEqual(notation(parse("def riff = phrase([0,1],[1,2],beats:4)"))[:2], ("♫ riff", "4 beats · 2 notes"))

    def test_beats_loops_and_cuts(self):
        e = engine(["play(phrase([0,1],[3/2,2],beats:2),beats:5)", "note(9)", "stop()"])
        self.assertEqual([(v.beat, v.degree) for v in play(e)],
                         [(0, 1), (F(3, 2), 2), (2, 1), (F(7, 2), 2), (4, 1), (5, 9)])
        e = engine(["play(phrase([0,1],[3/2,2],beats:2),beats:3/2)", "note(9)", "stop()"])
        self.assertEqual([(v.beat, v.degree) for v in play(e)], [(0, 1), (F(3, 2), 9)])
        e = engine(["mask([0,1],{play(phrase([0,1],beats:1),beats:3)})", "play(phrase(beats:1),beats:2)", "note(9)", "stop()"])
        self.assertEqual([(v.beat, v.degree) for v in play(e)], [(5, 9)])
        e = engine(["note(3,step:1)", "p = capture(\\main,start:0,end:1)", "play(p,beats:2)", "stop()"])
        self.assertEqual([v.beat for v in play(e)], [0, 1, 2])
        for beats in ("0", "-1"):
            e = engine([f"play(phrase([0,1],beats:1),beats:{beats})"])
            e.advance()
            self.assertIn("more than 0", e.heads[0].error)

    def test_phrase_transpose(self):
        def shifts(*cells):
            return [(v.degree, getattr(v, "semitones", 0)) for v in play(engine([*cells, "stop()"]))]
        p = "p = phrase([0,0],[1,[2,4]],beats:2)"
        self.assertEqual(shifts(p, "play(p.transpose(5))"), [(0, 5), (2, 5), (4, 5)])
        self.assertEqual(shifts(p, "q = p.transpose(5).mirror(axis:\\x).transpose(semitones:-2)", "play(q)", "play(p)")[-3:],
                         [(0, 0), (2, 0), (4, 0)])
        self.assertEqual(shifts(p, "transpose(12,{play([p.transpose(5),p].interleaveX(strip:8))})"),
                         [(0, 17), (2, 17), (4, 17), (0, 12), (2, 12), (4, 12)])
        self.assertEqual(shifts("note(3,step:1)", "p = capture(\\main,start:0,end:1)", "play(p.transpose(7))"),
                         [(3, 0), (3, 7)])
        e = engine([p, "play(p.transpose(5))", "stop()"])
        e.bindings["glass"]["pitch"] = dict(mode="raw", control="freq")
        self.assertEqual({getattr(v, "semitones", 0) for v in play(e)}, {0})

    def test_transpose_still_rewrites_cells_only_as_an_action(self):
        with self.assertRaisesRegex(ValueError, "is an instruction"):
            parse("x = cell(0,0).transpose(5)")
        e = engine(["c = cell(3,0)", "x = c.transpose(5)", "stop()", "note(0)"])
        while e.next_due() is not None:
            e.advance()
        self.assertIn("expected a phrase", e.heads[0].error)
        self.assertEqual(source(e.grid[3, 0]), "note(0)")
        e = engine(["c = cell(2,0)", "c.transpose(5)", "note(0)", "stop()"])
        self.assertEqual([v.semitones for v in play(e)], [5])

    def song(self, cells, timeline, entries):
        project = engine(cells).project
        project["song"] = arrangement(1, "A = 0\nB = 0\nC =", timeline, {0})
        project["song"]["entryCells"] = {k: {"0": v} for k, v in entries.items()}
        return Engine(project)

    def test_section_entry(self):
        riff = "def riff = phrase([0,1],[1/2,2],beats:1)"
        e = self.song(["note(9,step:1)", "<", riff], "A = 5/2\nB = 2", {"A": "set(amp:0.3); play(riff,beats:sectionLength)",
                                                                       "B": "transpose(3,{play(riff)})"})
        events = play(e, 9)
        self.assertEqual([(v.beat, v.degree, getattr(v, "semitones", 0)) for v in events],
                         [(0, 1, 0), (F(1, 2), 2, 0), (1, 1, 0), (F(3, 2), 2, 0), (2, 1, 0),
                          (F(5, 2), 1, 3), (3, 2, 3), (F(7, 2), 9, 0)])
        self.assertEqual({dict(v.controls)["amp"] for v in events[:5]}, {F(3, 10)})
        self.assertEqual({v.lane for v in events}, {(0,)})

    def test_section_change_cancels_the_rest(self):
        riff = "def riff = phrase([0,1],[1,2],[2,3],[3,4],beats:4)"
        # Another phrase, a flow, or leaving the arrangement section each replace what remains.
        for entry, expected in (("play(phrase([1/2,7],beats:2))", [(F(5, 2), 7)]),
                                ("flow(world.cell(1,0),\\right,2)", [(2, 8), (3, 8)])):
            e = self.song(["stop()", "note(8,step:1)", "note(8,step:1)", riff], "A = 2\nB = 2",
                          {"A": "play(riff,beats:8)", "B": entry})
            self.assertEqual([(v.beat, v.degree) for v in play(e, 4)], [(0, 1), (1, 2), *expected])
        e = self.song(["stop()", riff], "A = 2\nC = 2", {"A": "play(riff,beats:8)"})
        self.assertEqual([v.beat for v in play(e, 9)], [0, 1])

    def test_entry_replaces_a_running_flow_and_resumes_the_grid(self):
        e = self.song(["note(0,step:1)", "note(5,step:1)", "stop()", "note(8,step:1/2)"], "A = 1\nB = 3",
                      {"A": "flow(world.cell(3,0),\\right,3)", "B": "play(phrase([0,7],beats:1))"})
        self.assertEqual([(v.beat, v.degree) for v in play(e, 9)][-3:], [(1, 7), (2, 0), (3, 5)])

    def test_inherited_section_shifts_an_entry_phrase(self):
        e = self.song(["stop()", "def riff = phrase([0,1],beats:1)"], "A = 1\nB = 1",
                      {"A": "play(riff)", "B": "section(\\B,inherit:\\A,transpose:2,density:2)"})
        self.assertEqual([(v.beat, getattr(v, "semitones", 0)) for v in play(e, 9)], [(0, 0), (1, 2), (F(3, 2), 2)])

    def test_jump_and_snapshot_inside_an_entry_phrase(self):
        def make():
            return self.song(["stop()", "def riff = phrase([0,1],[1/2,2],beats:1)"], "A = 2\nB = 3",
                             {"A": "play(riff,beats:2)", "B": "play(riff.transpose(4),beats:3)"})
        full = make()
        play(full, 2)
        jump = engine_at_section(make(), 1)
        play(full, 3)
        play(jump, 3)
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "saved.json"
            write(path, snapshot(full))
            copy = load(path)
        rest = heard(play(full, 9))
        self.assertEqual(len(rest), 4)
        self.assertEqual(heard(play(jump, 9)), rest)
        self.assertEqual(heard(play(copy, 9)), rest)

    def test_entry_caption(self):
        self.assertEqual(entry_caption("play(riff, beats:8)"), "Play · riff · 8 beats")


RIFF = "def riff = phrase([0,60],[1,62,amp:0.2],[5/2,[64,67],hold:1],beats:4,amp:0.1,hold:1/2)"


class PhraseVariations(unittest.TestCase):
    def matches(self, expression, written):
        a, b = (engine([RIFF, f"play({text})", "stop()"]) for text in (expression, written))
        first, second = ([(v.beat, v.degree + v.semitones, v.controls, v.hold, v.lane) for v in play(e, 20)] for e in (a, b))
        self.assertEqual(first, second)

    def test_without_and_with(self):
        tail = "beats:4,amp:0.1,hold:1/2)"
        self.matches("riff.without(1)", "phrase([0,60],[5/2,[64,67],hold:1]," + tail)
        self.matches("riff.without(0, 5/2)", "phrase([1,62,amp:0.2]," + tail)
        # Change named values, change a pitch, and add notes that take the phrase's shared values.
        self.matches("riff.with([1,hits:2,step:1/2],[5/2,65],[3,70],[1/3,71,amp:0.3])",
                     "phrase([0,60],[1/3,71,amp:0.3],[1,62,amp:0.2,hits:2,step:1/2],[5/2,65,hold:1],[3,70]," + tail)
        self.matches("riff.with([0,61],[0,amp:0.3])", "phrase([0,61,amp:0.3],[1,62,amp:0.2],[5/2,[64,67],hold:1]," + tail)
        self.matches("riff", RIFF[11:])

    def test_mixes_with_other_phrase_methods(self):
        self.matches("riff.transpose(5).with([1,40],[3,41])",
                     "phrase([0,65],[1,40,amp:0.2],[5/2,[69,72],hold:1],[3,41],beats:4,amp:0.1,hold:1/2)")
        self.matches("riff.repeat(x:2).without(5).with([7,50])",
                     "phrase([0,60],[1,62,amp:0.2],[5/2,[64,67],hold:1],[4,60],[13/2,[64,67],hold:1],[7,50],beats:8,amp:0.1,hold:1/2)")
        e = engine([RIFF, "p = [riff,riff].interleaveY(strip:1)", "play(p.without(0,1))", "stop()"])
        self.assertEqual(len(play(e, 8)), 4)

    def test_two_events_on_one_beat(self):
        both = "phrase([0,60],[0,64],[1,1],beats:2)"
        self.matches(both + ".with([0,amp:0.2])", "phrase([0,60,amp:0.2],[0,64,amp:0.2],[1,1],beats:2)")
        self.matches(both + ".with([0,50])", "phrase([0,50],[1,1],beats:2)")
        self.matches(both + ".without(0)", "phrase([1,1],beats:2)")

    def test_inside_functions_and_from_state(self):
        e = engine([RIFF, "def fill(n) { play(riff.with([1,n])) }", "fill(50)", "play(riff.with([0,t]).without(1))", "stop()"])
        self.assertEqual([v.degree for v in play(e, 8)], [60, 50, 64, 67, 16, 64, 67])

    def test_variations_round_trip(self):
        for text in ("play(riff.without(4, 51/8))", "p = riff.with([1/3, 60, amp: 0.1], [2, hits: 2]).transpose(5)"):
            tree = parse(text)
            self.assertEqual(parse(source(tree)), tree, source(tree))
        self.assertEqual(source(parse("p = riff.with([6.375,hits:2]).without(4)")), "p = riff.with([6.375, hits: 2]).without(4)")

    def test_works_on_captured_phrases(self):
        e = engine(["note(3,step:1)", "note(4,step:1)", "p = capture(main,start:0,end:2)", "play(p.without(0))", "stop()"])
        self.assertEqual([(v.beat, v.degree) for v in play(e, 8)], [(0, 3), (1, 4), (3, 4)])

    def test_errors_name_the_beat(self):
        for text, message in {"riff.with()": "write changes", "riff.with([1])": "write changes", "riff.with(1)": "write changes",
                              "riff.without()": "beats to drop", "riff.without(beats:1)": "beats to drop",
                              "riff.with([1,beats:2])": "whole phrase", "riff.with([1,2,3])": "write changes"}.items():
            with self.subTest(text), self.assertRaisesRegex(ValueError, message):
                parse(f"play({text})")
        for text, message in {"riff.without(3)": "no note at beat 3", "riff.with([3,amp:0.1])": "Give a pitch",
                              "riff.with([4,1])": "outside 0 to 4", "riff.with([1,stp:1])": "stp",
                              "world.without(1)": "expects a phrase",
                              "capture(main,start:0,end:1).with([0,1])": "written phrase"}.items():
            with self.subTest(text), self.assertRaisesRegex(ValueError, message):
                play(engine(["note(1,step:1)", RIFF, f"play({text})"]), 3)

    def test_snapshot_keeps_shared_values(self):
        e = engine([RIFF, "p = riff.without(1)", "rest(1)", "play(p.with([1,50]))", "stop()"])
        play(e, 1)
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "saved.json"
            write(path, snapshot(e))
            copy = load(path)
        expected = play(e, 9)
        self.assertEqual(heard(play(copy, 9)), heard(expected))
        self.assertEqual(dict(expected[1].controls)["amp"], F(1, 10))


class NamedVariations(unittest.TestCase):
    def degrees(self, *cells, end=20):
        return [(v.beat, v.degree + v.semitones) for v in play(engine([*cells, "stop()"]), end)]

    def test_variation_plays_like_its_expression(self):
        for text in ("riff.without(1)", "riff.with([1,50],[3,51]).transpose(5)", "riff.repeat(x:2).mirror(axis:\\x)",
                     "[riff, riff.without(1)].interleaveX(strip:4)", "riff"):
            self.assertEqual(self.degrees(RIFF, f"def fill = {text}", "play(fill)"), self.degrees(RIFF, f"play({text})"), text)
        # Order in the grid does not matter, and variations can build on each other.
        self.assertEqual(self.degrees("def b = a.without(0)", "def a = riff.without(1)", "play(b)", RIFF),
                         self.degrees(RIFF, "play(riff.without(0,1))"))

    def test_variation_ignores_part_variables(self):
        self.assertEqual(self.degrees(RIFF, "def fill = riff.without(1)", "riff = phrase([0,1],[1,2],beats:2)", "play(fill)"),
                         self.degrees(RIFF, "play(riff.without(1))"))

    def test_source_and_label(self):
        text = "def fill = riff.with([1.5, hits: 2])"
        self.assertEqual(source(parse(text)), text)
        self.assertEqual(notation(parse(text))[:2], ("♫ fill", "riff.with([1.5, hits: 2])"))

    def test_editing_the_original_changes_the_variation(self):
        e = engine(["play(fill)", "<"], [RIFF, "def fill = riff.without(1)"])
        self.assertEqual([v.degree for v in play(e, 4)], [60, 64, 67])
        e.edit([(0, 1, "def riff = phrase([0,40],[1,41],beats:4)")], 4)
        self.assertEqual([v.degree for v in play(e, 8)], [40])
        for x, text, message in ((0, "def riff = phrase([0,40],beats:4)", "fill: the phrase has no note at beat 1"),
                                 (0, "", "fill uses riff"), (1, "def fill = fill.without(1)", "itself: fill → fill")):
            with self.subTest(text), self.assertRaisesRegex(ValueError, message):
                e.edit([(x, 1, text)], 8)
        self.assertEqual([v.degree for v in play(e, 12)], [40])

    def test_errors_when_loading(self):
        for text, message in {"def a = gone.without(1)": "a uses gone", "def a = riff.without(3)": "a: the phrase has no note at beat 3",
                              "def a = riff.with([0,t])": "only constants", "def a = riff.reharmonise(chord:[0])": "depends on the part",
                              "def a = riff.randomise(target:\\pitch)": "depends on the part", "def a = riff.transpose(t)": "only constants",
                              "def a = riff.with([0,stp:1])": "stp", "def a = world.without(1)": "a uses world",
                              "def a = [riff,4].interleaveX(strip:1)": "only constants"}.items():
            with self.subTest(text), self.assertRaisesRegex(ValueError, message):
                engine([RIFF, text])
        with self.assertRaisesRegex(ValueError, "itself: a → b → a"):
            engine(["def a = b.without(1)", "def b = a.without(1)"])
        chain = [RIFF] + [f"def v{i} = {'riff' if not i else f'v{i-1}'}.transpose(1)" for i in range(16)]
        engine(chain[:16])
        for cells in (chain, chain[::-1]):
            with self.assertRaisesRegex(ValueError, "at most 16 deep"):
                engine(cells)
        e = engine(["", "rest(1)"])
        with self.assertRaisesRegex(ValueError, "a uses gone"):
            e.edit([(0, 0, "def a = gone.without(1)")])

    def test_snapshot(self):
        e = engine([RIFF, "def fill = riff.without(1)", "play(fill)", "play(fill)", "stop()"])
        play(e, 2)
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "saved.json"
            write(path, snapshot(e))
            copy = load(path)
        self.assertEqual(heard(play(copy, 9)), heard(play(e, 9)))


class StepPatterns(unittest.TestCase):
    def same(self, steps, phrase, setup=()):
        a, b = (engine([*setup, f"play({text})", "stop()"]) for text in (steps, phrase))
        self.assertEqual(heard(play(a, 20)), heard(play(b, 20)))
        self.assertTrue(play(engine([*setup, f"play({steps})", "stop()"]), 20) or "[_" in steps)

    def test_round_trip_keeps_the_written_form(self):
        for text in (r"def pulse = steps([38, _, [41, 45], _], step: 1/2, amp: [0.1, _], hold: 1/8, instrument: \bass)",
                     "p = steps([t % 7, _], step: 1 / t)", "play(steps([0, 1], step: 1, amp: [[0.1, 0.2], 0.3], hits: [2, _]))"):
            tree = parse(text)
            self.assertEqual(parse(source(tree)), tree, source(tree))
            self.assertIn("steps([", source(tree))

    def test_steps_rests_chords_and_lists(self):
        self.same("steps([0,_,[2,4],7,_], step:1/2, amp:[0.1,0.05], hold:1/8)",
                  "phrase([0,0,amp:0.1],[1,[2,4],amp:0.05],[3/2,7,amp:0.1],beats:5/2,hold:1/8)")
        self.same("steps([0,1,2], step:1, amp:[0.1,_])", "phrase([0,0,amp:0.1],[1,1],[2,2,amp:0.1],beats:3)", ("set(amp:0.03)",))
        self.same("steps([_,_], step:1)", "phrase(beats:2)")

    def test_strokes_fill_their_step(self):
        self.same("steps([0,1], step:1/2, hits:[3,_], amp:[[0.1,0.05,0.02],0.2])",
                  "phrase([0,0,hits:3,step:1/2,amp:[0.1,0.05,0.02]],[1/2,1,amp:0.2],beats:1)")
        self.same("steps([0,1], step:1/2, amp:0.1).with([1/2,hits:2])",
                  "phrase([0,0],[1/2,1,hits:2,step:1/2],beats:1,amp:0.1)")

    def test_step_can_be_an_expression_and_need_not_fit_the_tick(self):
        self.same("steps([0,_,1], step:1/n)", "phrase([0,0],[1/2,1],beats:3/4)", ("n = 4",))
        for count in (1, 5, 7):
            self.same(f"steps([{','.join(['0'] * count)}], step:1/7)",
                      "phrase(" + "".join(f"[{i}/7,0]," for i in range(count)) + f"beats:{count}/7,column:1/7)")

    def test_works_as_a_named_phrase_in_functions_and_variations(self):
        e = engine(["play(fill)", "bass(3)", "stop()"],
                   ["def pulse = steps([0,_,1,_], step:1/2)", "def fill = pulse.without(1).with([3/2,5]).transpose(2)",
                    "def bass(root) { play(steps([root,_,root+4,_], step:1/4)) }"])
        self.assertEqual([(v.beat, v.degree + v.semitones) for v in play(e, 9)], [(0, 2), (F(3, 2), 7), (2, 3), (F(5, 2), 7)])
        title, detail, *_ = notation(e.grid[0, 1])
        self.assertEqual((title, detail), ("♫ pulse", "2 beats · 2 notes"))

    def test_snapshot(self):
        e = engine(["p = steps([0,_,1,_], step:1/2, amp:[0.1,0.2])", "wait(1)", "play(p)", "stop()"])
        play(e, F(1, 2))
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "saved.json"
            write(path, snapshot(e))
            copy = load(path)
        self.assertEqual(heard(play(copy, 9)), heard(play(e, 9)))

    def reversed(self, *cells, end=8):
        return [(v.beat, v.degree) for v in play(engine([*cells, "stop()"]), end)]

    def test_mirror_reverses_whole_steps(self):
        for step in (F(1), F(1, 2), F(1, 3), F(1, 4), F(1, 7), F(1, 8), F(3, 4)):
            self.assertEqual(self.reversed(f"play(steps([0,_,4,7], step:{step}).mirror(axis:\\x))"),
                             [(0, 7), (step, 4), (3 * step, 0)], step)
        tune = "steps([0,2,4,7], step:1/2)"
        backwards = [(0, 7), (F(1, 2), 4), (1, 2), (F(3, 2), 0)]
        for text in (f"{tune}.mirror(axis:\\x)", f"{tune}.duplicate().mirror(axis:\\both)",
                     f"{tune}.repeat(x:2).sliceX(start:0,end:8).mirror(axis:\\x)",
                     "steps([0,2,4,7], step:1/2, column:1/2).mirror(axis:\\x)",
                     f"{tune}.randomise(target:\\pitch, amount:0).mirror(axis:\\x)"):
            self.assertEqual(self.reversed(f"play({text})", end=2), backwards, text)
        self.assertEqual(self.reversed(f"play({tune}.mirror(axis:\\x).mirror(axis:\\x))"),
                         self.reversed(f"play({tune})"))

    def test_mirror_keeps_places_inside_a_step(self):
        # A roll and an added offbeat stay the same distance after the start of their step.
        self.assertEqual(self.reversed("play(steps([0,5], step:1, hits:[2,_]).with([7/4,9]).mirror(axis:\\x))"),
                         [(0, 5), (F(3, 4), 9), (1, 0), (F(3, 2), 0)])

    def test_columns_still_count_for_other_changes(self):
        tune = "steps([0,2,4,7], step:1/2)"
        # Slices and strips are still counted in ticks, and an explicit column still decides.
        self.assertEqual(self.reversed(f"play({tune}.sliceX(start:0,end:4))"), [(0, 0), (F(1, 2), 2)])
        self.assertEqual(self.reversed(f"play([{tune},phrase([0,9],beats:2)].interleaveX(strip:4))"),
                         [(0, 0), (F(1, 2), 2), (1, 9), (2, 4), (F(5, 2), 7)])
        self.assertEqual(self.reversed("play(steps([0,2], step:1/2, column:1/4).mirror(axis:\\x))"),
                         [(F(1, 4), 2), (F(3, 4), 0)])
        # A slice through the middle of a step is no longer made of whole steps.
        self.assertEqual(self.reversed(f"play({tune}.sliceX(start:1,end:4).mirror(axis:\\x))"), [(F(1, 4), 2)])

    def test_reversible_phrases_survive_a_snapshot(self):
        e = engine(["p = steps([0,2], step:1)", "wait(1)", "play(p.mirror(axis:\\x))", "stop()"])
        play(e, F(1, 2))
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "saved.json"
            write(path, snapshot(e))
            copy = load(path)
        self.assertEqual([(v.beat, v.degree) for v in play(copy, 9)], [(1, 2), (2, 0)])

    def test_mistakes(self):
        for text, message in (("steps([0,1])", "step length"), ("steps([], step:1)", "at least one"),
                              ("steps([0,_], step:1, amp:[0.1,0.2])", "2 values for 1 note"),
                              ("steps([0], step:1, beats:4)", "its own length"), ("steps([0], step:[1,2])", "one step length"),
                              ("steps(0, 1)", "write steps as"), ("steps([0], step:1, step:2)", "duplicate")):
            with self.assertRaisesRegex(ValueError, message):
                parse(f"play({text})")
        with self.assertRaises(ValueError):
            engine(["def pulse = steps([0], step:0)", "stop()"])
        with self.assertRaises(ValueError):
            engine(["def pulse = steps([0], step:1, wrong:2)", "stop()"])

    def test_older_scores_can_keep_their_own_steps_function(self):
        e = engine(["steps(3)", "stop()"], ["def steps(n) { note(n) }"])
        self.assertEqual([v.degree for v in play(e, 4)], [3])
