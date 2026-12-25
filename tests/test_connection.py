"""boustro's connection to scsynth, checked against a fake server on a local UDP port."""

import time
import unittest
from unittest.mock import patch

from boustro import server
from boustro.files import EXAMPLES, load
from boustro.server import Server, Transport
from boustro.syntax import Error
from tests.fake_scsynth import BLOCK, RATE, FakeScsynth


def wait(until, seconds=2.0):
    deadline = time.monotonic() + seconds
    while not until() and time.monotonic() < deadline:
        time.sleep(0.005)
    return until()


class Connection(unittest.TestCase):
    def setUp(self):
        self.fake = FakeScsynth()
        self.addCleanup(self.fake.close)
        self.engine = load(EXAMPLES / "melody.json")
        self.server = None

    def connect(self):
        self.server = Server(self.engine.bindings, EXAMPLES, port=self.fake.port)
        self.addCleanup(self.disconnect)
        return self.server

    def disconnect(self):
        if self.server.ready:
            self.fake.silent = False
            self.server.lost = False
            self.server.close()

    def play_first_note(self):
        s = self.connect()
        events = self.engine.advance(audio=True)
        stamp = time.time() + 0.1
        self.assertTrue(s.dispatch(self.engine.now, events, stamp))
        self.assertTrue(wait(lambda: self.fake.addresses("/s_new")[1:]))
        s.poll()
        return s, events, stamp

    def sent(self, address):
        return [m for m in self.fake.addresses(address)]

    def test_handshake_loads_definitions_and_makes_a_private_group(self):
        s = self.connect()
        self.assertTrue(s.ready)
        self.assertEqual((s.processing_block, s.server_rate), (BLOCK, RATE))
        order = [m[1] for m in self.fake.addresses()]
        self.assertEqual(order[:2], ["/status", "/notify"])
        self.assertLess(order.index("/notify"), order.index("/g_new"))
        self.assertGreater(len(self.sent("/d_recv")) + len(self.sent("/d_load")), 1)
        group = self.sent("/g_new")[0][2]
        self.assertEqual(group[:1], [s.group])
        self.assertIsNone(s.process)

    def test_client_number_sets_the_node_range(self):
        self.fake.client, self.fake.logins = 3, 8
        s = self.connect()
        self.assertEqual(s.group >> 26, 3)

    def test_a_refused_login_is_reported_and_leaves_nothing_behind(self):
        self.fake.refuse["/notify"] = "too many users"
        with self.assertRaisesRegex(Error, "too many users"):
            Server(self.engine.bindings, EXAMPLES, port=self.fake.port)
        self.assertFalse(self.sent("/g_new"))
        self.assertFalse(self.sent("/quit"))

    def test_a_note_is_one_timestamped_bundle_in_the_private_group(self):
        s, events, stamp = self.play_first_note()
        tag, _, args = self.sent("/s_new")[-1]
        self.assertAlmostEqual(tag / 2**32 - 2208988800, stamp, places=4)
        self.assertEqual(args[0], s.synth_names.get("glass", self.engine.bindings["glass"]["synthDef"]))
        controls = dict(zip(args[4::2], args[5::2]))
        self.assertAlmostEqual(controls["freq"], 261.6256, places=3)
        self.assertEqual(controls["gate"], 1)
        self.assertAlmostEqual(controls["i_boustroHold"], float(events[0].hold) / 2, places=5)
        self.assertEqual(s.live, {args[1]})
        self.assertEqual(args[1] >> 26, 0)

    def test_a_voice_that_ends_is_forgotten(self):
        s, _, _ = self.play_first_note()
        node = next(iter(s.live))
        s.send(server.message("/n_free", node))
        self.assertTrue(wait(lambda: (s.poll(), not s.live)[1]))
        self.assertEqual(s.watched, {})
        self.assertIn(node, s.ends)

    def test_a_message_to_a_voice_that_already_ended_does_not_stop_playback(self):
        s = self.connect()
        s.send(server.message("/n_set", 999999, "gate", 0))
        self.assertTrue(wait(lambda: (s.poll(), s.errors)[1]))
        self.assertIn("not found", s.errors[-1])

    def test_a_refused_note_stops_playback_with_the_reason(self):
        s = self.connect()
        self.fake.refuse["/s_new"] = "SynthDef not found"
        s.dispatch(self.engine.now, self.engine.advance(audio=True), time.time())
        with self.assertRaisesRegex(Error, "SynthDef not found"):
            wait(lambda: s.poll(), 1.0)

    def test_a_stuck_voice_is_freed_and_named_once(self):
        self.fake.keep_released = True
        with patch.object(server, "STUCK_SECONDS", 0.05):
            s, _, _ = self.play_first_note()
            node = next(iter(s.live))
            self.assertIn(node, s.watched)
            self.assertTrue(wait(lambda: (s.poll(), s.notices)[1]))
        self.assertIn("glass: a note was still sounding", s.notices[0])
        self.assertTrue(wait(lambda: [node] in [m[2] for m in self.sent("/n_free")]))
        self.assertNotIn(node, s.live)
        self.assertEqual(len(s.notices), 1)

    def test_a_server_that_stops_answering_is_noticed(self):
        with patch.object(server, "PING_SECONDS", 0.02), patch.object(server, "LOST_SECONDS", 0.15):
            s = self.connect()
            for _ in range(20):  # Answered pings keep the connection alive.
                s.poll()
                time.sleep(0.01)
            self.assertFalse(s.exited)
            self.assertGreater(len(self.sent("/status")), 2)
            self.fake.silent = True
            with self.assertRaisesRegex(Error, "scsynth stopped responding"):
                wait(lambda: s.poll(), 2.0)
            self.assertTrue(s.exited)
            with self.assertRaisesRegex(Error, "scsynth stopped responding"):
                s.poll()

    def test_a_stalled_editor_is_not_mistaken_for_a_lost_server(self):
        with patch.object(server, "PING_SECONDS", 0.02), patch.object(server, "LOST_SECONDS", 0.1):
            s = self.connect()
            time.sleep(0.03)
            s.poll()  # Sends a ping, which the server answers at once.
            time.sleep(0.25)  # Nobody reads the answer for longer than the limit.
            s.poll()
            self.assertFalse(s.exited)

    def test_closing_frees_only_its_own_group_and_never_quits_the_server(self):
        s, _, _ = self.play_first_note()
        group = s.group
        s.close()
        self.assertEqual([m[2] for m in self.sent("/g_freeAll")], [[group]])
        self.assertIn([group], [m[2] for m in self.sent("/n_free")])
        self.assertTrue(wait(lambda: self.sent("/notify")[-1][2] == [0]))
        self.assertFalse(self.sent("/quit"))
        self.assertFalse(self.sent("/clearSched"))

    def test_the_transport_sends_ahead_and_releases_notes(self):
        s = self.connect()
        t = Transport(self.engine, s)
        t.start()
        deadline = time.monotonic() + 1.2
        while time.monotonic() < deadline:
            t.pump()
            time.sleep(0.003)
        t.pause()
        name = s.synth_names.get("glass", self.engine.bindings["glass"]["synthDef"])
        notes = [m for m in self.sent("/s_new") if m[2][0] == name]
        self.assertGreaterEqual(len(notes), 2)
        stamps = [m[0] / 2**32 - 2208988800 for m in notes]
        self.assertEqual(stamps, sorted(stamps))
        self.assertAlmostEqual(stamps[1] - stamps[0], float(self.engine_step()) * 60 / float(self.engine.tempo), places=4)
        self.assertEqual(t.late, 0)

    def engine_step(self):
        project = load(EXAMPLES / "melody.json")
        first = project.advance(audio=True)[0].beat
        while not (events := [e for e in project.advance(audio=True) if hasattr(e, "degree")]):
            pass
        return events[0].beat - first


if __name__ == "__main__":
    unittest.main()
