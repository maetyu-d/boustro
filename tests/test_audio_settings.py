import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from boustro.audio_settings import load_blocks, save_blocks


class AudioSettings(unittest.TestCase):
    def test_independent_block_defaults_and_recovery(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "settings" / "audio-blocks.json"
            with patch("boustro.audio_settings.settings_path", return_value=path):
                self.assertEqual(load_blocks(), (0, 1))
                save_blocks(128, 16)
                self.assertEqual(load_blocks(), (128, 16))
                save_blocks(0, 64)
                self.assertEqual(load_blocks(), (0, 64))
                path.write_text('{"playback": true, "wav": 32}')
                self.assertEqual(load_blocks(), (0, 32))
                path.write_text('{"playback": 64, "wav": 0}')
                self.assertEqual(load_blocks(), (64, 1))
                path.write_text('invalid')
                self.assertEqual(load_blocks(), (0, 1))
