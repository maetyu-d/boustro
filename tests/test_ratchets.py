import tempfile
import unittest
from fractions import Fraction as F
from pathlib import Path

from boustro.audition import capture_head
from boustro.core import Engine
from boustro.files import EXAMPLES, load, snapshot, write
from boustro.render import Score
from boustro.server import decode
from boustro.syntax import parse


class Ratchets(unittest.TestCase):
    def setUp(self):
        self.bank = load(EXAMPLES / "acid-techno.json").bindings

    def engine(self, cells, instrument="snare309"):
        return Engine(dict(
            version=1, grid=dict(width=len(cells), height=1),
            bindings=[self.bank[instrument]],
            cells=[dict(x=x, y=0, source=src) for x, src in enumerate(cells)],
        ))

    def run_score(self, engine):
        result = []
        while engine.next_due() is not None:
            result.extend(engine.advance())
            self.assertFalse(engine.heads[0].error, engine.heads[0].error)
        return result

    def test_three_strokes_match_three_cells_and_next_note(self):
        tail = ["note(53, step:1)", "stop()"]
        amps = ["0.14", "0.09", "0.06"]
        compact = self.engine(["note(49, step:1/4, hits:3, amp:[0.14,0.09,0.06])", *tail])
        expanded = self.engine([f"note(49,step:1/12,amp:{a})" for a in amps] + tail)
        events = self.run_score(compact)
        self.assertEqual(events, self.run_score(expanded))
        self.assertEqual([e.beat for e in events], [0, F(1,12), F(1,6), F(1,4)])
        phrase = capture_head(compact, 0, 0, F(1,4), F(1,4))
        head = compact.heads[0]
        head.locals["roll"] = phrase
        follow = compact.eval(parse(r"roll.follow([53,50], from:\amp, to:\amp)"), head)
        self.assertEqual([(t, e.degree, dict(e.controls)["amp"]) for t, _, e in follow.strokes()],
                         [(e.beat, pitch, F(a)) for e, pitch, a in zip(events, [53,50,53], amps)])
        sustain = compact.eval(parse("roll.sustain(55)"), head)
        self.assertEqual([(t, e.hold) for t, _, e in sustain.strokes()], [(0,F(5,12))])

    def test_queued_strokes_keep_source_cell_after_move_and_resume(self):
        engine = self.engine(["note(49,step:1/4,hits:3)", "stop()"])
        engine.advance()
        self.assertEqual(engine.heads[0].x, 1)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "roll.json"
            write(path, snapshot(engine))
            resumed = load(path)
            engine.queue = [item[:3] for item in engine.queue]
            write(path, snapshot(engine))
            legacy = load(path)
        self.assertEqual(self.run_score(resumed), self.run_score(legacy))
        self.assertEqual([(t, pos) for t, _, kind, pos in resumed.trace if kind == "event"],
                         [(F(1,12), (0,0)), (F(1,6), (0,0))])

    def test_dynamic_quintuplet_chords_and_snapshot(self):
        engine = self.engine(["n = 5", "set(step:1/4)", "note([49,53], hits:n, amp:0.1)", "stop()"])
        initial = engine.advance()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "roll.json"
            write(path, snapshot(engine))
            resumed = load(path)
        tail = self.run_score(engine)
        self.assertEqual(tail, self.run_score(resumed))
        self.assertEqual([(e.beat, e.degree) for e in initial + tail],
                         [(F(i,20), pitch) for i in range(5) for pitch in (49,53)])
        self.assertEqual(engine.now, F(1,4))

    def test_per_stroke_articulation_uses_one_303_node(self):
        engine = self.engine(["note(36)", "note(48,hits:3,hit:[0,1,0],slide:0.15,"
                              "params:(accent:[1,0,1]))", "stop()"], "accent303")
        score = Score(engine)
        commands = []
        while engine.next_due() is not None:
            events = engine.advance()
            commands.extend(decode(packet) for packet in score.commands(engine.now, events))
        self.assertEqual([cmd for cmd, _ in commands], ["/s_new", "/n_set", "/n_set", "/n_set"])
        for (_, args), hit, accent in zip(commands[1:], (0,1,0), (1,0,1)):
            params = dict(zip(args[1::2], args[2::2]))
            self.assertEqual(args[0], commands[0][1][1])
            self.assertEqual((params["t_hit"], params["t_accent"]), (hit, accent))
            self.assertAlmostEqual(params["slide"], 0.15)

    def test_reject_invalid_counts_and_lists_before_first_hit(self):
        for fields in ("hits:0", "hits:-1", "hits:2.5", "hits:true",
                       "hits:3,amp:[0.2,0.1]", "hits:2,amp:[0.1,2]"):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                self.engine([f"note(49,{fields})"])
        engine = self.engine(["n = 3", "note(49,hits:n,amp:[0.2,0.1])"])
        self.assertEqual(engine.advance(), [])
        self.assertIn("one value per hit", engine.heads[0].error)
        self.assertFalse(engine.queue or engine.history)

    def test_part_leaving_scene_cancels_remaining_strokes(self):
        p = self.engine(["note(49,step:2,hits:8)"]).project
        p["song"] = dict(beatsPerBar=4, scenes={"Roll":[0], "Quiet":[]},
                         timeline=[dict(scene="Roll", beats=1), dict(scene="Quiet", beats=1)])
        self.assertEqual([e.beat for e in self.run_score(Engine(p))], [0,F(1,4),F(1,2),F(3,4)])

    def test_legacy_synth_control_named_hits(self):
        self.bank["snare309"]["controls"]["hits"] = {"min":0, "max":8}
        engine = self.engine(["note(49,hits:0.5)", "stop()"])
        event, = self.run_score(engine)
        self.assertEqual(dict(event.controls)["hits"], F(1,2))
