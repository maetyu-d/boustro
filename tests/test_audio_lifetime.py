import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock

from boustro.editor import Editor
from boustro.server import Server, decode

ROOT = Path(__file__).resolve().parents[1]


class AudioLifetime(unittest.TestCase):
    def test_control_pipe_eof_reaps_child(self):
        with tempfile.TemporaryDirectory() as tmp:
            marker = Path(tmp) / "pid"
            child = "import os,sys,time;from pathlib import Path;Path(sys.argv[1]).write_text(str(os.getpid()));time.sleep(60)"
            with subprocess.Popen(
                [
                    sys.executable,
                    str(ROOT / "boustro/audio_host.py"),
                    sys.executable,
                    "-c",
                    child,
                    str(marker),
                ],
                stdin=subprocess.PIPE,
            ) as host:
                try:
                    deadline = time.monotonic() + 4
                    while not marker.exists() and time.monotonic() < deadline:
                        time.sleep(0.01)
                    pid = int(marker.read_text())
                finally:
                    host.stdin.close()
                self.assertEqual(host.wait(timeout=3), 0)
                with self.assertRaises(ProcessLookupError):
                    os.kill(pid, 0)

    def test_external_panic_frees_only_owned_group(self):
        server = object.__new__(Server)
        server.prepare_ramps()
        server.process = None
        server.group = 1234
        server.registered = True
        server.horizon = 0
        server.send = Mock()
        server.sock = Mock()
        server.panic()
        self.assertEqual(
            [decode(call.args[0]) for call in server.send.call_args_list],
            [("/n_free", [1234]), ("/notify", [0])],
        )
        server.sock.close.assert_called_once()

    def test_button_stops_transport_queue_voices_and_audition(self):
        editor = Mock()
        server = editor.server
        head = Mock()
        editor.e.heads = {0: head}
        editor.e.queue = [1]
        editor.e.voices = {1: 2}
        Editor.all_sound_off(editor)
        self.assertFalse(editor.t.playing)
        self.assertIsNone(editor.server)
        self.assertIsNone(editor.t.server)
        self.assertEqual(
            (editor.e.queue, editor.e.voices, head.status), ([], {}, "stopped")
        )
        server.panic.assert_called_once()
        editor.audition.stop_playback.assert_called_once()
