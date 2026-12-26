"""Borrowed Light's choir plays a chord every two beats, so its voices must end with their notes."""

import unittest

from boustro.files import EXAMPLES, load


class BorrowedLight(unittest.TestCase):
    def test_choir_uses_the_shared_hall_instead_of_a_reverb_per_voice(self):
        # With its own reverb each voice outlives its note by several chords;
        # about 33 of them at once overloaded the sound server.
        project = load(EXAMPLES / "showcases/borrowed-light.json").project
        pad = [c["source"] for c in project["cells"] if c["source"].startswith("choir_pad:")]
        self.assertEqual(len(pad), 1)
        self.assertIn("revMix:0", pad[0])
        entries = [source for scene in project["song"]["entryCells"].values()
                   for source in scene.values() if "flow(choir_pad" in source]
        self.assertEqual(len(entries), 10)
        for source in entries:
            self.assertIn("send(\\smallHall,", source)


if __name__ == "__main__":
    unittest.main()
