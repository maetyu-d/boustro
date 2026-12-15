import unittest
import tempfile
from pathlib import Path
from tests.test_boustro import engine
from boustro.files import snapshot, load, write
from boustro.core import mapped_pitch


class Harmony(unittest.TestCase):
    def test_shared_change_and_snapshot(self):
        e = engine([r'harmony(\band,root:D3,mode:\dorian)', 'wait(1)',
                    r'harmony(\band,root:F3,mode:\lydian)', 'stop()'],
                   [r'followHarmony(\band)', 'chord(0,voices:4,step:1)', 'chord(0)', 'stop()'])
        e.add_head(0,1,'right','main','glass',True)
        def pitches(score):
            events = score.advance()
            self.assertFalse(any(h.error for h in score.heads.values()), [h.error for h in score.heads.values()])
            return [round(mapped_pitch(score.bindings[v.binding],v.degree,v.semitones),2) for v in events]
        self.assertEqual(pitches(e), [146.83,174.61,220.0,261.63])
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'state.json'
            write(path,snapshot(e))
            self.assertEqual(pitches(load(path)),[174.61,220.0,261.63])

    def test_local_ratchet_and_exit(self):
        e = engine([r'scale(\minor,root:60)', 'chord(-1,hits:2)',r'followHarmony(\off)','note(5)'])
        e.bindings['glass']['pitch'] = dict(mode='midi',control='freq')
        self.assertEqual([[v.degree for v in e.advance()] for _ in range(3)],[[58,62,65],[58,62,65],[5]])

    def test_invalid(self):
        for c in [r'scale(\missing)', 'chord(0, voices:17)']:
            with self.assertRaises(ValueError):
                engine([c])

    def test_voicings(self):
        for options, expected in [
            ('inversion:1', [64,67,72]), ('inversion:-1', [55,60,64]),
            ('inversion:3', [72,76,79]), ('spread:1', [60,64,79]),
            ('voices:4,drop:2', [55,60,64,71]), ('voices:4,drop:[2,4]', [48,55,64,71]),
            ('inversion:rand(1)+1', [64,67,72])]:
            e = engine([r'scale(\major)', f'chord(0,{options})'])
            e.bindings['glass']['pitch'] = dict(mode='midi',control='freq')
            self.assertEqual([v.degree for v in e.advance()], expected)
        for bad in ('drop:4','drop:[2,2]','inversion:1/2','spread:-1','voiceLead:1'):
            with self.assertRaises(ValueError):
                engine([f'chord(0,{bad})'])

    def test_voice_leading_after_mask_and_snapshot(self):
        e = engine([r'scale(\major)', 'chord(0)', 'mask([0],{chord(14)})',
                    r'scale(\major,root:F4)', 'chord(0,voiceLead:true)'])
        e.advance()
        self.assertEqual(e.advance(), [])
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'state.json'
            write(path,snapshot(e))
            e = load(path)
        e.advance()
        self.assertEqual(e.heads[0].last_chord,(60,65,69))
