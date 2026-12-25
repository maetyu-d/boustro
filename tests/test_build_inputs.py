import hashlib
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from dependencies import fetch


class BuildInputTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.source = root / "input.whl"
        self.source.write_bytes(b"pinned")
        self.digest = hashlib.sha256(b"pinned").hexdigest()
        self.folder = root / "cache"

    def test_downloads_then_reuses_verified_file(self):
        target = fetch(self.source.as_uri(), self.digest, self.folder)
        self.assertEqual(target.read_bytes(), b"pinned")
        self.source.unlink()
        self.assertEqual(fetch(self.source.as_uri(), self.digest, self.folder), target)

    def test_replaces_a_damaged_cached_file(self):
        self.folder.mkdir()
        (self.folder / "input.whl").write_bytes(b"part")
        target = fetch(self.source.as_uri(), self.digest, self.folder)
        self.assertEqual(target.read_bytes(), b"pinned")

    def test_rejects_a_wrong_download(self):
        with self.assertRaisesRegex(SystemExit, "Checksum mismatch"):
            fetch(self.source.as_uri(), "0" * 64, self.folder)
        self.assertEqual(list(self.folder.iterdir()), [])
