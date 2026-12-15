"""Check the musical contrasts of the ten menu studies, including exact beat placement."""
from fractions import Fraction as F
import unittest

from boustro.core import Event, RampStart
from boustro.files import EXAMPLES, LANGUAGE_STUDIES, load
from boustro.notation import notation
from boustro.sampling import AudioReplay
from tests.test_composition import play


class LanguageStudies(unittest.TestCase):
    def study(self, number):
        _, filename = LANGUAGE_STUDIES[number - 1]
        e = load(EXAMPLES / "showcases" / filename)
        for cell in e.grid.values():
            notation(cell)
        self.assertEqual(e.song.end, 16)
        self.events = play(e, 17, audio=True)
        self.assertIsNone(e.next_due())
        self.assertTrue(all(h.status == "stopped" for h in e.heads.values()))
        notes = [v for v in self.events if isinstance(v, Event) and v.audible]
        self.assertTrue(notes)
        return notes

    def test_splice(self):
        self.study(1)
        tape = [v for v in self.events if isinstance(v, AudioReplay)]
        self.assertTrue(tape[0].reverse)
        self.assertEqual([v.left * 8 for v in tape[1:9]], [0,0,2,1,4,7,6,3])
        self.assertEqual([v.beats for v in tape[9:12]], [F(1,3)] * 3)
        self.assertEqual(tape[-1].start + tape[-1].beats, 16)

    def test_late_train(self):
        notes = self.study(2)
        self.assertEqual([v.beat for v in notes if v.lane == (0,)], list(range(16)))
        hats = [v.beat for v in notes if v.lane == (1,)]
        self.assertEqual([hats[i] for i in (1,17,49)], [F(1,4), 4+F(67,200), 12+F(1,4)])

    def test_turning_five(self):
        notes = self.study(3)
        pitch = [v.degree for v in notes]
        self.assertEqual(pitch[:5], pitch[5:10][::-1])
        self.assertEqual(pitch[24:29], [4,7,6,0,2])

    def test_slow_glass(self):
        self.assertEqual({n.beat for n in self.study(4)}, {0,8})
        peaks = [v.end for v in self.events if isinstance(v,RampStart) and v.target == 4600]
        self.assertEqual(peaks, [4,10,14])

    def test_side_street(self):
        notes = self.study(5)
        classes = lambda t: {round(v.semitones)%12 for v in notes if v.beat == t}
        self.assertEqual(classes(4), {5,9,0,4})
        self.assertEqual(classes(6), {5,8,0})
        self.assertEqual(classes(10), {2,6,9})
        self.assertEqual(classes(14), classes(0))

    def test_answer_line(self):
        notes = self.study(6)
        lead = [v for v in notes if v.lane == (0,)]
        answer = [v for v in notes if v.lane == (1,)]
        self.assertEqual([(v.beat,v.degree) for v in answer if v.beat<12],
                         [(v.beat,v.degree+7) for v in lead if 4<=v.beat<12])
        self.assertTrue(any(v.beat>=12 for v in answer))
        self.assertFalse(any(a.beat<=b.beat<a.beat+a.hold for a in lead for b in answer if b.beat>=12))

    def test_crossroads(self):
        notes = self.study(7)
        self.assertEqual([v.degree for v in notes[8:14]], [0,1,6,7,4,2])
        self.assertEqual([v.degree for v in notes if v.beat==F(17,2)], [4,-3])
        last = [v.beat for v in notes if v.beat>=12]
        self.assertGreater(last[1]-last[0],last[-1]-last[-2])

    def test_second_story(self):
        notes = self.study(8)
        self.assertEqual([v.semitones for v in notes if 8<=v.beat<12], [7]*10)
        self.assertEqual([v.degree for v in notes[:5]], [v.degree for v in notes[-5:]])

    def test_one_bell(self):
        notes = self.study(9)
        self.assertEqual(len(notes),20)
        for n in notes:
            params = dict(n.controls)
            self.assertEqual(params['cutoff'],400+10000*params['amp'])

    def test_loaded_dice(self):
        notes = self.study(10)
        self.assertEqual(notes,self.study(10))
        walk = [v.degree for v in notes if v.lane == (1,)]
        self.assertEqual(len(walk),8)
        self.assertTrue(all(abs(a-b)==1 for a,b in zip(walk,walk[1:])))
        transitions = {0:[4,2],2:[4,7],4:[7,0],7:[0]}
        chain = [0]+[v.degree for v in notes if v.lane == (2,)]
        for a,b in zip(chain,chain[1:]):
            self.assertIn(b,transitions[a])
