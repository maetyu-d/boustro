import unittest
from unittest.mock import MagicMock, patch

from boustro import server
from boustro.syntax import Error


class ServerStartupTests(unittest.TestCase):
    def start(self, managed, replies_at, exited=False):
        """Start against a fake clock. Return the time at which startup ended."""
        now = [0.0]
        process = MagicMock()
        process.poll.return_value = 1 if exited else None

        def receive(_):
            now[0] += 0.1
            return ("/status.reply", []) if now[0] >= replies_at else ("", [])

        def connected(*_):
            raise Error("connected")

        with patch.object(server.time, "monotonic", lambda: now[0]), \
                patch.object(server.subprocess, "Popen", return_value=process), \
                patch.object(server.Server, "send"), \
                patch.object(server.Server, "receive", receive), \
                patch.object(server.Server, "await_reply", connected):
            with self.assertRaises(Error) as caught:
                server.Server({}, ".", managed=managed)
        return str(caught.exception), now[0]

    def test_private_server_may_start_slowly(self):
        self.assertEqual(self.start(True, replies_at=15)[0], "connected")

    def test_silent_private_server_times_out(self):
        self.assertEqual(self.start(True, replies_at=99)[0], "scsynth did not respond")

    def test_exited_private_server_fails_at_once(self):
        reason, elapsed = self.start(True, replies_at=99, exited=True)
        self.assertEqual(reason, "managed scsynth exited")
        self.assertLess(elapsed, 1)

    def test_missing_external_server_keeps_the_short_limit(self):
        reason, elapsed = self.start(False, replies_at=99)
        self.assertEqual(reason, "scsynth did not respond")
        self.assertLess(elapsed, 7)
