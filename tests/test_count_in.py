import unittest
from unittest.mock import Mock, patch

from fractions import Fraction
from boustro.core import Engine
from boustro.files import engine_at_section, new_project
from boustro.server import Transport


class CountIn(unittest.TestCase):
    @patch("boustro.server.time.time", return_value=1000)
    @patch("boustro.server.time.monotonic")
    def test_three_beats_before_first_event(self, clock, wall):
        clock.return_value = 10
        engine = new_project()
        server = Mock(releases=[])
        t = Transport(engine, server)
        t.start(3)
        for i in range(3):
            clock.return_value = 10 + i * t.spb + 0.01
            t.pump()
            self.assertFalse(engine.history)
            clock.return_value += t.lookahead
            t.pump()
            self.assertEqual(t.count_number, i + 1)
        clicks = [c.args for c in server.click.call_args_list]
        self.assertEqual([accent for _, accent in clicks], [True, False, False])
        for i, (stamp, _) in enumerate(clicks):
            self.assertAlmostEqual(stamp, 1000 + t.lookahead + i * t.spb)
        clock.return_value = 10 + 3 * t.spb + t.lookahead
        t.pump()
        self.assertEqual(t.count_number, 0)
        self.assertEqual(engine.history[0].beat, 0)
        self.assertAlmostEqual(server.dispatch.call_args.args[2], clicks[0][0] + 3 * t.spb)

    def test_cancel_before_downbeat(self):
        t = Transport(new_project())
        t.start(4)
        t.pump()
        t.pause()
        t.pump()
        self.assertFalse(t.playing or t.count_number or t.engine.history)

    @patch("boustro.server.time.time", return_value=1000)
    @patch("boustro.server.time.monotonic")
    def test_section_count_in_and_carried_voices(self, clock, wall):
        project = new_project().project
        project["playheads"].append(dict(project["playheads"][0], id=1))
        project["cells"] = [dict(x=0, y=0, source="note(54,step:4,hold:3)")]
        project["song"] = dict(beatsPerBar=3, scenes={"Both": [0, 1], "Solo": [1]},
                               timeline=[dict(scene="Both", beats="4/3"), dict(scene="Solo", beats=4)])
        engine = engine_at_section(Engine(project), 1)
        server = Mock(releases=[])
        t = Transport(engine, server)
        clock.return_value = 10
        t.start(engine.song.meter)
        for i in range(3):
            clock.return_value = 10 + i * t.spb + 0.01
            t.pump()
            self.assertEqual(t.audible, float(Fraction(4, 3)))
            server.dispatch.assert_not_called()
        self.assertEqual(server.click.call_count, 3)
        clock.return_value = 10 + 3 * t.spb + t.lookahead
        t.pump()
        beat, restored, stamp = server.dispatch.call_args_list[0].args
        self.assertEqual(beat, Fraction(4, 3))
        self.assertEqual([(v.lane, v.hold) for v in restored], [((1,), Fraction(5, 3))])
        self.assertAlmostEqual(stamp, 1000 + t.lookahead + 3 * t.spb)
        self.assertEqual(engine.song_index, 2)
