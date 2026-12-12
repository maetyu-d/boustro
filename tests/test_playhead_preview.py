from fractions import Fraction
from threading import Event
import unittest

from boustro.audition import first_playhead_bar, revoice_bar
from boustro.core import mapped_pitch
from boustro.files import EXAMPLES, load
from boustro.instruments import standard_banks


class PlayheadPreviewTests(unittest.TestCase):
    def test_pressure_phrase_keeps_performed_timing_and_articulation(self):
        score = load(EXAMPLES / "copper-return.json")
        beat = score.song.starts[4]
        events, start, duration = first_playhead_bar(score.project, 1, beat, score.song.meter, Event())
        self.assertEqual((start, duration, len(events)), (80, 4, 9))
        candidate = standard_banks(EXAMPLES)["Acid"]["slide303"]
        bindings, notes, _ = revoice_bar(events, start, duration, score.bindings, candidate, EXAMPLES)
        for played, original in zip(notes, events):
            self.assertEqual(played.beat, original.beat - start)
            self.assertEqual(played.hold, min(original.hold, duration - played.beat))
            self.assertAlmostEqual(mapped_pitch(bindings[played.binding], played.degree),
                                   mapped_pitch(score.bindings[original.binding], original.degree))
            for key in ("accent", "slide"):
                self.assertEqual(dict(played.controls)[key], dict(original.controls)[key])
        self.assertEqual(candidate["pitch"]["mode"], "midi")
        self.assertEqual(score.now, Fraction(0))
