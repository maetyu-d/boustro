from fractions import Fraction as F
from pathlib import Path
import tempfile
import unittest

from boustro.core import parse
from boustro.files import load, snapshot, write
from tests.test_boustro import engine
from tests.test_counter_resets import advance_to


class CounterRamps(unittest.TestCase):
    def test_seeded_target_interpolation_and_snapshot(self):
        e = engine(["n = 12", r"rampCounter(\n, to: rand(7), beats: 3/2)"] + ["rest(1/4)"] * 10)
        advance_to(e, 0)
        h = e.heads[0]
        target = h.counter_ramps["n"].target
        self.assertIn(target, range(7))
        rng = h.rng.getstate()
        advance_to(e, F(3,4))
        self.assertEqual(h.locals["n"], (12 + target) / 2)
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "state.json"
            write(path, snapshot(e))
            restored = load(path)
        for state in (e, restored):
            advance_to(state, 2)
            self.assertEqual(state.heads[0].locals["n"], target)
            self.assertEqual(state.heads[0].rng.getstate(), rng)

    def test_retarget_reset_and_integer_clock(self):
        e = engine([r"rampCounter(\t, to: 5, beats: 2)"] + ["rest(1/2)"] * 12)
        h = e.heads[0]
        advance_to(e, 1)
        self.assertEqual(e.eval(parse("t"), h), 2)
        e.eval(parse(r"rampCounter(\t, to: 8, beats: 1)"), h)
        advance_to(e, F(3,2))
        self.assertEqual(e.eval(parse("t"), h), 5)
        advance_to(e, F(5,2))
        self.assertEqual(e.eval(parse("t"), h), 10)
        e.eval(parse(r"rampCounter(\t, to: 0, beats: 1)"), h)
        e.eval(parse(r"resetCounter(\t, chance: 0)"), h)
        self.assertIn("t", h.counter_ramps)
        e.eval(parse(r"resetCounter(\t)"), h)
        self.assertEqual(e.eval(parse("t"), h), 0)
        self.assertFalse(h.counter_ramps)
