"""What the load meter says for the server's reports."""

import unittest

from boustro.load_meter import BUSY, CALM, HOLD, OVER, reading


class LoadMeterTests(unittest.TestCase):
    def test_levels(self):
        self.assertEqual(reading(None, None, 0), (0.0, "Load –", CALM))
        self.assertEqual(reading((20, 45), None, 0), (0.45, "Load 45%", CALM))
        self.assertEqual(reading((50, 82), None, 0), (0.82, "Load 82%", BUSY))
        self.assertEqual(reading((70, 161), 0, 0), (1.0, "Overload", OVER))

    def test_a_short_overload_stays_visible(self):
        self.assertEqual(reading((20, 40), 10, 10 + HOLD / 2)[1], "Overload")
        self.assertEqual(reading((20, 40), 10, 10 + HOLD)[1], "Load 40%")


if __name__ == "__main__":
    unittest.main()
