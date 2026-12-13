from array import array
from fractions import Fraction as F
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock
import wave

from boustro.core import Engine, parse
from boustro.effects import STOCK_RETURNS, stock_return
from boustro.files import EXAMPLES, load, save_project_folder, snapshot, write
from boustro.render import Score, export_wav
from boustro.server import Server, decode, live_resources, server_binary
from tests.test_boustro import BASE


def score(cells, count=1):
    p = dict(BASE, grid=dict(width=len(cells), height=1),
                effects=[dict(id=f"echo{i}", synthDef="boustroEcho", file="synthdefs/effects/boustroEcho.scsyndef",
                              controls=dict(time=dict(control="delaySeconds", unit="beats", min=0),
                                            decay=dict(control="decaySeconds")), defaults=dict(time="3/4", decay=0))
                         for i in range(count)], cells=[dict(x=i, y=0, source=s) for i,s in enumerate(cells)])
    del p["sequences"]
    return Engine(p)


class EffectReturns(unittest.TestCase):
    def test_arrangement_captions_accept_multiple_entry_actions(self):
        from boustro.arranger import entry_caption
        caption = entry_caption(r"gain(-6); fx(\smash, crunch:12); send(\smash, 0.9)")
        self.assertIn("gain", caption)
        self.assertIn(r"fx(\smash", caption)
        self.assertIn(r"send(\smash", caption)

    def test_entry_assignment_and_send_share_downbeat(self):
        project = score(["rest(1)"]).project
        project["song"] = dict(beatsPerBar=4, scenes={"A": [0]},
                               timeline=[dict(scene="A", beats=4)],
                               entryCells={"A": {"0": r"amount = 1/4; send(\echo0, amount)"}})
        engine = Engine(project)
        engine.advance()
        self.assertEqual(engine.heads[0].sends["echo0"].at(0), F(1, 4))
        with self.assertRaises(ValueError):
            parse(r"amount = 1/4; send(\echo0, amount)")
        project["song"]["entryCells"]["A"]["0"] = "amount = 1/4; note(3)"
        with self.assertRaises(ValueError):
            Engine(project)

    def test_many_instances_share_definition_and_restore_separately(self):
        e = score([*(f"send(\\echo{i}, 1/2)" for i in range(12)), r"fx(\echo3, time: 1/2)",
                   r"send(\echo3, to:0, beats:2)", "rest(1)", "rest(3)"], 12)
        s = Score(e)
        s.instrument_definitions(e.bindings, EXAMPLES)
        s.assign_ramp_buses(1024, 256, 2)
        packets = [decode(m) for m in s.commands(0, e.advance(audio=True))]
        self.assertFalse(e.heads[0].error)
        self.assertEqual(len(set(s.effect_names.values())), 1)
        self.assertEqual(len(set(s.return_buses.values())), 12)
        self.assertEqual(len(set(s.return_nodes.values())), 12)
        self.assertIn(("/n_set", [s.return_nodes["echo3"], "delaySeconds", 0.25]), packets)
        e.advance()
        with TemporaryDirectory() as d:
            folder = Path(d)/"saved.boustro"
            saved = save_project_folder(folder, e.project, EXAMPLES)
            self.assertEqual(len(set(b["file"] for b in saved["effects"])), 1)
            reloaded = load(folder/"project.json")
            Score(reloaded).instrument_definitions(reloaded.bindings, folder)
            state = Path(d)/"snap.json"
            write(state, snapshot(e))
            restored = load(state)
            self.assertEqual(restored.effect_values, e.effect_values)
            self.assertEqual(restored.heads[0].sends["echo3"].at(1), F(1,4))
        for invalid in (r"send(\unknown,1)", r"send(\echo0,-1)", r"fx(\echo0,typo:1)"):
            with self.assertRaises(ValueError):
                e.eval(parse(invalid), e.heads[0])

    @unittest.skipUnless(Path(server_binary()[0]).is_file(), "scsynth required")
    def test_two_timed_returns_only_repeat_first_stab(self):
        cells = [r"send(\echo0, 1)", r"send(\echo1, 1/2)", r"fx(\echo1, time:3/2)",
                 "note(0, hold:1/32, step:1/2)", r"send(\echo0,0)", r"send(\echo1,0)",
                 "rest(3/2)", "note(5, hold:1/32, step:2)", "stop()"]
        with TemporaryDirectory() as d:
            def render(cells):
                path = Path(d)/"audio.wav"
                export_wav(score(cells, 2).project, EXAMPLES, path, 0, 4, 0)
                with wave.open(str(path)) as wav:
                    return array("h", wav.readframes(wav.getnframes()))[::2]
            wet = render(cells)
            dry = render([">" if s.startswith(("send", "fx")) else s for s in cells])
            self.assertGreater(max(dry[:2000]), 1000)
            for frame in range(len(dry)):
                expected = dry[frame]
                for offset, level in ((18000, 1), (36000, 0.5)):
                    if 0 <= frame-offset < 12000:
                        expected += dry[frame-offset]*level
                self.assertAlmostEqual(wet[frame], expected, delta=4, msg=f"frame {frame}")

    @unittest.skipUnless(Path(server_binary()[0]).is_file(), "scsynth required")
    def test_shared_post_gain_send_with_fade(self):
        def render(folder, wet):
            cells = [r"send(\echo0,to:1,beats:1/2)", "gain(-6)", "note(0,hold:3/8,step:2)", "stop()"]
            e = score(cells if wet else [">", *cells[1:]])
            project = e.project
            project["grid"]["height"] = project["sequences"][0]["height"] = 2
            project["playheads"].append(dict(project["playheads"][0], id=1, y=1))
            second = [r"send(\echo0,1)" if wet else ">", "note(5,hold:3/8,step:2)", "stop()"]
            project["cells"].extend(dict(x=i, y=1, source=v) for i,v in enumerate(second))
            path = folder/"combined.wav"
            export_wav(project, EXAMPLES, path, 0, 2, 0)
            with wave.open(str(path)) as stream:
                return array("h", stream.readframes(stream.getnframes()))[::2]

        with TemporaryDirectory() as d:
            folder = Path(d)
            mixed, dry = render(folder, True), render(folder, False)
            # At the end of the send fade both parts feed at unity. Their delayed
            # sum must match the original dry mix, including the first part's trim.
            for frame in range(12000, 12600, 7):
                self.assertAlmostEqual(mixed[18000+frame]-dry[18000+frame], dry[frame], delta=5)

    @unittest.skipUnless(Path(server_binary()[0]).is_file(), "scsynth required")
    def test_stock_effects_process_audio_and_mono_pan_preserves_dry_image(self):
        with TemporaryDirectory() as d:
            def take(preset=None):
                p = score([">", "note(3, step:1, hold:1/2)", "stop()"]).project
                if preset:
                    p["effects"] = [stock_return(preset)]
                    p["cells"][0]["source"] = f"send(\\{preset},0.6)"
                    if preset in ("body", "tape", "metal"):
                        p["effects"][0].setdefault("defaults", {})["pan"] = -1
                out = Path(d)/"effect.wav"
                export_wav(p, EXAMPLES, out, 0, 2, 0, block_size=32)
                with wave.open(str(out)) as stream:
                    return array("h", stream.readframes(stream.getnframes()))
            dry = take()
            for preset in STOCK_RETURNS:
                with self.subTest(preset=preset):
                    mix = take(preset)
                    difference = [a-b for a,b in zip(mix,dry)]
                    self.assertGreater(max(map(abs,difference[::2])), 20)
                    if preset in ("body", "tape", "metal"):
                        self.assertLessEqual(max(map(abs,difference[1::2])), 2)
                    else:
                        self.assertGreater(max(map(abs,difference[1::2])), 20)

    def test_hall_preparation_and_activation(self):
        s = Server.__new__(Server)
        s.prepare_ramps()
        s.effects = {name: dict(stock_return("hall"), id=name) for name in ("short", "long")}
        s.effect_names = {"short":"testJP", "long":"testJP"}
        s.group, s.next_id = 1, 1000
        s.send, s.sync = Mock(), Mock()
        s.assign_ramp_buses(256, 128, 2)
        s.prepare_halls()
        self.assertEqual(s.sleeping_returns, {"short", "long"})
        self.assertEqual(s.sync.call_count, 2)
        s.prepare_halls()
        self.assertEqual(s.sync.call_count, 2)
        messages = []
        s.ensure_return("short", messages)
        self.assertEqual([decode(m) for m in messages], [("/n_run", [s.return_nodes["short"], 1])])
        self.assertEqual(s.sleeping_returns, {"long"})
        self.assertEqual(live_resources({}, effects=s.effects)[:4], ("-z", "64", "-m", "73728"))
        self.assertEqual(live_resources({}, 1, s.effects)[:2], ("-z", "1"))
