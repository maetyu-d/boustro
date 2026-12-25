import unittest
from unittest.mock import Mock, patch
from fractions import Fraction as F

from boustro.core import Engine, ControlChange, RampStart
from boustro.files import EXAMPLES, load
from boustro.instruments import binding_timing, controls
from boustro.render import Score, frame_timetag
from boustro.sampling import AudioReplay
from boustro.server import BLOCK_SIZES, DEFAULT_BLOCK_SIZE, Transport, bundle, decode, live_resources, synth_resources


class SampleTiming(unittest.TestCase):
    def test_vinegar_engine_breaks_fill_every_section(self):
        engine = load(EXAMPLES / "showcases/vinegar-engine.json")
        cuts = []
        while engine.next_due() is not None and engine.next_due() <= engine.song.end:
            events = engine.advance(audio=True)
            self.assertFalse([h.error for h in engine.heads.values() if h.error])
            cuts.extend(e for e in events if isinstance(e, AudioReplay) and e.head == 3)
        starts = list(engine.song.starts)
        self.assertTrue(all(start % 16 == 0 for start in starts))
        for name, start, end in zip(engine.song.names, starts, [*starts[1:], engine.song.end]):
            if name in ("Cut the plate", "Soft hands"):
                continue
            now = start
            for cut in (c for c in cuts if start <= c.start < end):
                self.assertEqual(cut.start, now, name)
                now = cut.start + cut.beats
            # The outro stops cutting twelve beats before the end.
            self.assertEqual(now, end - 12 if name == "Rinse" else end, name)

    def test_nrt_stamp_selects_exact_block_and_sample(self):
        for rate in (44100, 48000, 96000):
            for size in BLOCK_SIZES:
                increment = (size << 32) // rate
                for base in (0, rate * 307, rate * 3611):
                    for frame in range(base, base + max(65, size + 1)):
                        stamp = frame_timetag(frame, rate, size)
                        block = (stamp - 1) // increment
                        offset = round(F((stamp - block*increment)*rate, 1 << 32))
                        self.assertEqual(block*size + offset, frame)

    def test_ntp_epoch_preserves_fractional_word(self):
        for time in (1_800_000_000 + n/2**22 for n in range(9)):
            stamp = int.from_bytes(bundle(time, [])[8:16], "big")
            self.assertEqual(stamp - (2208988800 << 32), int(time * 2**32))

    def test_dispatch_deadline_counts_submillisecond_lateness_for_sent_bundles(self):
        transport = Transport(load(EXAMPLES / "first-steps.json"))
        with patch("boustro.server.time.monotonic", return_value=10.00025):
            transport.check_deadline(10, False)
            transport.check_deadline(11, True)
            transport.check_deadline(10, True)
        self.assertEqual(transport.late, 1)
        self.assertAlmostEqual(transport.max_lateness, 0.00025)

    def test_live_defaults_fit_bell_siphon_and_preserve_explicit_precision(self):
        score = load(EXAMPLES / "showcases/bell-siphon.json")
        self.assertEqual(live_resources(score.bindings)[:4], ("-z", "64", "-m", "262144"))
        for name in ("gutterBody", "galdrFrozenChoir"):
            renamed = {"userAlias": dict(score.bindings[name], id="userAlias")}
            self.assertEqual(live_resources(renamed)[:2], ("-z", "64"))
        self.assertEqual(live_resources(score.bindings, 1)[:2], ("-z", "1"))
        self.assertEqual(live_resources(score.bindings, 32)[:2], ("-z", "32"))
        self.assertEqual(live_resources({"acid": score.bindings["accent303"]}), synth_resources(1))

    def test_private_block_size(self):
        self.assertEqual(DEFAULT_BLOCK_SIZE, 1)
        for size in (1, 8, 16, 32, 64, 128, 256):
            self.assertIn(size, BLOCK_SIZES)
            self.assertEqual(live_resources({}, size)[:2], ("-z", str(size)))
        for invalid in (0, 2, 32.0, True):
            with self.assertRaises(ValueError):
                synth_resources(invalid)
        self.assertEqual(synth_resources(1)[:2], ("-z", "1"))

    def test_ramps_use_the_owned_partition_and_release_it_on_stop_or_range_end(self):
        e = load(EXAMPLES / "copper-return.json")
        s = Score(e)
        s.instrument_definitions(e.bindings, EXAMPLES)
        s.assign_ramp_buses(8, 10, 2, client=1, clients=2)
        self.assertEqual((s.free_buses, s.free_audio_buses), ([6, 7], [8, 9]))
        names = ("amp", "slide")
        first = [RampStart(0, 0, "accent303", name, 0, 1, 1) for name in names]
        msgs = [decode(m) for m in s.commands(0,first)]
        self.assertEqual([args[0] for path,args in msgs if path == "/s_new"], ["boustroAudioLine","boustroControlLine"])
        self.assertFalse(s.commands(F(1,2), [ControlChange(F(1,2),0,"accent303","amp",F(1,2))]))
        second = RampStart(F(1,2), 0, "accent303", "amp", F(1,2), 0, 1)
        self.assertEqual([decode(m)[0] for m in s.commands(second.beat, [second])], ["/n_free","/s_new"])
        self.assertEqual(len(s.commands(F(3,4), [], (0,))), 2)
        self.assertEqual((sorted(s.free_buses), sorted(s.free_audio_buses)), ([6, 7], [8, 9]))
        s.commands(1, [RampStart(1, 0, "accent303", "amp", 0, 1, 2)])
        self.assertEqual([decode(m)[0] for m in s.finish_range()], ["/n_free"])
        self.assertFalse(s.bus_ramps or s.coarse_ramps)

    def test_unavailable_shared_buses_keep_updates_on_the_correct_voice(self):
        e = load(EXAMPLES / "copper-return.json")
        s = Score(e)
        s.assign_ramp_buses(1, 2, 2, client=0, clients=2)
        s.persistent[((0,), "accent303")] = 4321
        first = RampStart(0, 0, "accent303", "amp", 0, 1, 1)
        tick = ControlChange(F(1,96), 0, "accent303", "amp", F(1,96))
        self.assertEqual(decode(s.commands(0, [first])[0]), ("/n_set", [4321, "amp", 0]))
        self.assertEqual(decode(s.commands(tick.beat, [tick])[0])[1][:2], [4321, "amp"])
        self.assertEqual(s.coarse_ramps, 1)

    def test_live_range_boundary_precedes_the_next_note_and_snaps_to_a_frame(self):
        e = load(EXAMPLES / "first-steps.json")
        server = Mock(server_rate=48000, releases=[])
        transport = Transport(e, server)
        end = F(1, 1111)
        with patch("boustro.server.time.monotonic", return_value=10), patch("boustro.server.time.time", return_value=1010):
            transport.start()
            with patch("boustro.server.time.monotonic", return_value=10.01):
                transport.pump(until=end)
                transport.pump(until=end)
        ends = [c.args for c in server.dispatch.call_args_list if c.args[0] == end]
        stamp = 1010.1 + round(end * transport.spb * 48000) / 48000
        self.assertEqual(len(ends), 1)
        self.assertAlmostEqual(ends[0][2], stamp)
        self.assertEqual(ends[0][3], e.heads)

    def test_private_hold_port_is_opt_in(self):
        b = load(EXAMPLES / "first-steps.json").project["bindings"][0]
        data = (EXAMPLES / b["file"]).read_bytes()
        self.assertTrue(binding_timing(b, data)[1])
        self.assertNotIn("i_boustroHold", controls(EXAMPLES / b["file"])[1])
        self.assertFalse(binding_timing(dict(b, gate=dict(b["gate"], release=-1)), data)[1])
        old = dict(b, synthDef="boustroTone", controls={"amp": {}})
        self.assertFalse(binding_timing(old, (EXAMPLES/"synthdefs/boustroTone.scsyndef").read_bytes())[1])

    def test_held_voice_stops_early_and_legacy_gate_still_releases(self):
        b = load(EXAMPLES / "first-steps.json").project["bindings"][0]
        e = Engine(dict(version=1, grid=dict(width=1,height=1), bindings=[b],
                        cells=[dict(x=0,y=0,source="note(0,hold:1,step:2)")]))
        for timed, stop, amount in ((True, False, 0), (True, True, 1), (False, False, 1)):
            score = Score(e)
            if timed:
                score.timed_gates.add(b["id"])
            event = e.event(e.heads[0], b["id"], 0, {"hold": 1})
            _, args = decode(score.commands(0, [event])[0])
            self.assertEqual("i_boustroHold" in args, timed)
            messages = score.commands(F(1,3) if stop else 1, [], (0,) if stop else ())
            self.assertEqual(len(messages), amount)
            if messages:
                self.assertEqual(decode(messages[0]), ("/n_set", [args[1], "gate", 0]))
            self.assertFalse(score.releases)
