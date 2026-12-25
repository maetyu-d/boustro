import tempfile
import unittest
from fractions import Fraction as F
from pathlib import Path
from unittest.mock import Mock

from tests.test_boustro import engine
from boustro.core import ControlChange, Engine, Event, RampStart
from boustro.files import EXAMPLES, engine_at_section, load, snapshot, write
from boustro.instruments import binding_ramps, controls
from boustro.render import Score
from boustro.server import Transport, decode
from boustro.song import entry_instruction


class ControlRamps(unittest.TestCase):
    def test_resume_reinstates_remaining_ramp_before_first_note(self):
        e = engine([r"ramp(\amp,from:0,to:1,beats:1)", "rest(1/2)", "note(0)", "stop()"])
        while e.next_due() <= F(1,4):
            e.advance()
        server = Mock()
        Transport(e, server).start()
        beat, batch, _ = server.dispatch.call_args.args
        self.assertEqual(beat, F(1,4))
        self.assertEqual(batch, [RampStart(beat,0,"glass","amp",F(1,4),1,1)])

    def test_compiled_mapping_and_native_303_segment(self):
        b = load(EXAMPLES/"copper-return.json").bindings["accent303"]
        path = EXAMPLES/b["file"]
        data = path.read_bytes()
        self.assertEqual(binding_ramps(b, data), {"cutoff"})
        self.assertNotIn("boustroTo_cutoff", controls(path)[1])
        with self.assertRaisesRegex(ValueError, "missing SynthDef control.*typo"):
            binding_ramps(dict(b, controls={"brightness":{"control":"typo"}}), data)
        with self.assertRaisesRegex(ValueError, "file contains boustroAccent303"):
            binding_ramps(dict(b, synthDef="otherVoice"), data)
        p = engine([""] * 5).project
        p["bindings"] = [b]
        p["playheads"][0]["instrument"] = b["id"]
        p["cells"] = [dict(x=i,y=0,source=s) for i,s in enumerate((
            r"ramp(\cutoff,from:400,to:2000,beats:1)", "note(36,hit:1,step:1/4)",
            r"ramp(\cutoff,to:500,beats:1/2)", "note(43,hit:0,slide:0.1,step:1/2)",
            "note(36,hit:1,step:2)"))]
        e = Engine(p)
        score = Score(e)
        score.native_controls[b["id"]] = binding_ramps(b, data)
        msgs = []
        while e.next_due() <= 1:
            batch = e.advance(audio=True)
            msgs.extend((e.now,*decode(m)) for m in score.commands(e.now,batch))
        self.assertEqual([(t,c) for t,c,_ in msgs], [(0,"/s_new"),(F(1,4),"/n_set"),
                                                       (F(1,4),"/n_set"),(F(3,4),"/n_set")])
        initial = dict(zip(msgs[0][2][4::2], msgs[0][2][5::2]))
        self.assertEqual([initial[k] for k in ("cutoff","boustroTo_cutoff","boustroTime_cutoff","t_boustroRamp_cutoff")],
                         [400,2000,0.5,1])
        self.assertEqual(msgs[1][2][1:], ["cutoff",800,"boustroTo_cutoff",500,"boustroTime_cutoff",0.25,"t_boustroRamp_cutoff",1])
        self.assertNotIn("cutoff", msgs[2][2])
        last = dict(zip(msgs[3][2][1::2], msgs[3][2][2::2]))
        self.assertEqual((last["cutoff"], last["boustroTime_cutoff"]), (500,0))

    def test_gated_voice_joins_then_freezes_its_native_ramp(self):
        e = engine([r"ramp(\amp,from:0,to:1,beats:1)", "rest(1/4)",
                    "note([0,2],amp:0.3,hold:1/4,step:1)", "stop()"])
        score = Score(e)
        score.native_controls["glass"] = {"amp"}
        msgs = []
        while e.next_due() is not None:
            batch = e.advance(audio=True)
            msgs.extend((e.now,*decode(m)) for m in score.commands(e.now,batch))
        self.assertEqual([t for t,_,_ in msgs], [F(1,4)]*2+[F(1,2)]*2)
        for t,kind,args in msgs[:2]:
            self.assertEqual(kind, "/s_new")
            fields = dict(zip(args[4::2],args[5::2]))
            self.assertEqual((fields["amp"],fields["boustroTo_amp"],fields["boustroTime_amp"]), (0.25,1,0.375))
        for t,kind,args in msgs[2:]:
            self.assertEqual((kind,args[1:]), ("/n_set",["gate",0,"boustroTime_amp",-1]))

    def messages(self, engine):
        score = Score(engine)
        result = []
        while engine.next_due() is not None:
            self.assertLess(engine.next_due(), 10)
            batch = engine.advance(audio=True)
            for head in engine.heads.values():
                self.assertFalse(head.error, head.error)
            result.extend((engine.now, *decode(m)) for m in score.commands(engine.now, batch, engine.stopped_parts))
        return result

    def test_held_chord_owner_isolation_and_release(self):
        e = engine(["emit([0,4], amp:0.2, hold:3/4)", r"ramp(\amp, to:0.8, beats:1)", "wait(1)",
                    "note(3,step:1/4)", "stop()"], ["note(8,step:2,hold:2)", "stop()"])
        e.add_head(0, 1, "right", "main", "glass", True)
        messages = self.messages(e)
        at = lambda beat: [(p, a) for t, p, a in messages if t == beat]
        nodes = [a[1] for p, a in at(0) if p == "/s_new"]
        self.assertEqual(len(nodes), 3)
        self.assertEqual(at(F(1,2)), [("/n_set", [nid, "amp", 0.5]) for nid in nodes[:2]])
        self.assertEqual(at(F(3,4)), [("/n_set", [nid, "gate", 0]) for nid in nodes[:2]])
        self.assertFalse(at(F(7,8)))
        self.assertEqual(len(e.history), 4)
        self.assertEqual(dict(e.history[-1].controls)["amp"], F(4,5))

    def test_retarget_between_ticks_and_resume_nested_defaults(self):
        score = engine(["set(params:(amp:0.2))", "emit(0,hold:2)", r"ramp(\amp,to:0.8,beats:1)",
                        "wait(1/192)", r"ramp(\amp,to:0.1,beats:1/96)", "wait(1/96)",
                        "note(4)", "stop()"])
        score.advance()
        replacement, = score.advance(audio=True)
        self.assertEqual(replacement.value, F(1,5) + F(3,5)/192)
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)/"ramp.json"
            write(p, snapshot(score))
            restored = load(p)
        while score.next_due() is not None:
            self.assertEqual(score.next_due(), restored.next_due())
            self.assertEqual(score.advance(audio=True), restored.advance(audio=True))
        self.assertEqual(dict(restored.history[-1].controls)["amp"], F(1,10))
        self.assertEqual(dict(restored.history[0].controls)["amp"], F(1,5))

    def test_persistent_ramp_and_ratchet_keep_one_node_and_exact_onsets(self):
        b = load(EXAMPLES/"copper-return.json").bindings["accent303"]
        project = engine([""] * 4).project
        project["cells"] = [dict(x=x,y=0,source=src) for x, src in enumerate([
            r"ramp(\cutoff,from:400,to:2000,beats:1)",
            "note(36,step:1,hits:3,hit:[1,0,0],slide:0.12,cutoff:500)",
            "note(43,step:1/4)", "stop()"])]
        project["bindings"] = [b]
        project["playheads"][0]["instrument"] = b["id"]
        e = Engine(project)
        messages = self.messages(e)
        starts = [args for _, path, args in messages if path == "/s_new"]
        self.assertEqual(len(starts), 1)
        nid = starts[0][1]
        self.assertEqual([beat for beat, _, args in messages if "t_hit" in args],
                         [0, F(1,3), F(2,3), 1])
        half = [args for beat, _, args in messages if beat == F(1,2)]
        self.assertEqual(half, [[nid, "cutoff", 1200]])
        self.assertEqual([dict(e.controls)["cutoff"] for e in e.history],
                         [400, 400+F(1600,3), 400+F(3200,3), 2000])

    def test_arrangement_departure_cancels_ramp_and_legacy_snapshots(self):
        p = engine(["note(0,step:4,hold:4)"]).project
        p["song"] = dict(beatsPerBar=4, scenes={"A":[0],"B":[]},
                         entryCells={"A":{"0":r"ramp(\amp, to:1, beats:8)"}},
                         timeline=[dict(scene="A",beats=1),dict(scene="B",beats=1)])
        e = Engine(p)
        self.messages(e)
        self.assertFalse(e.ramps or e.voices)
        self.assertEqual(e.now, 2)
        legacy = snapshot(Engine(p))
        del legacy["state"]["ramps"]
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)/"old.json"
            write(path, legacy)
            self.assertFalse(load(path).ramps)

    def test_invalid_controls_do_not_replace_a_working_ramp(self):
        project = engine(["note(1)"]).project
        b = project["bindings"][0]
        b["controls"].update(init={"rate":"initial"}, tap={"control":"t_hit"}, lifetime={"control":"gate"})
        for text in (r"ramp(\init,to:1,beats:1)", r"ramp(\tap,to:1,beats:1)",
                     r"ramp(\lifetime,to:1,beats:1)", r"ramp(\unknown,to:1,beats:1)",
                     r"ramp(\amp,to:2,beats:1)", r"ramp(\amp,from:-1,to:1,beats:1)",
                     r"ramp(\amp,to:0,beats:0)", r"x = ramp(\amp,to:1,beats:2)"):
            project["cells"][0]["source"] = text
            with self.subTest(text=text), self.assertRaises(ValueError):
                Engine(project)
        e = engine([r"ramp(\amp,to:0.8,beats:1)", "bad = 2", r"ramp(\amp,to:bad,beats:1)"])
        e.advance()
        self.assertIn("must be between 0 and 1", e.heads[0].error)
        self.assertEqual(next(iter(e.ramps.values())).target, F(4,5))
        self.assertEqual(entry_instruction(r"ramp(\amp,to:1,beats:sectionLength)").args[0], "ramp")
        b["policy"] = "oneShot"
        project["cells"][0]["source"] = r"ramp(\amp,to:1,beats:1)"
        with self.assertRaisesRegex(ValueError, "gated or persistent"):
            Engine(project)

    def test_two_pressure_pickups_have_one_attack_and_different_cutoff_slopes(self):
        full = load(EXAMPLES/"copper-return.json")
        for i, duration in ((4,16),(6,48)):
            e = engine_at_section(full,i)
            start = e.now
            changes, notes = [], []
            while e.next_due() < start+2:
                batch = e.advance(audio=True)
                changes.extend(c for c in batch if isinstance(c,ControlChange) and c.head==1)
                notes.extend(n for n in batch if isinstance(n,Event) and n.lane==(1,))
            self.assertEqual([(n.beat-start,n.degree,dict(n.controls)["hit"]) for n in notes],
                             [(0,36,1),(1,43,0)])
            self.assertEqual(len(changes),192)
            self.assertEqual([c.value for c in changes],
                             [350 + F(2850 * k, 96 * duration) for k in range(192)])
