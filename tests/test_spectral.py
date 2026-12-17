"""Exercise the actual native graphs, including a cue inside a server block."""
from array import array
from fractions import Fraction as F
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import wave

from boustro.core import Engine, Spectral
from boustro.files import EXAMPLES, snapshot, load, write
from boustro.render import export_wav, Score
from boustro.server import decode, playback_block, server_binary
from tests.test_boustro import engine


class SpectralCommands(unittest.TestCase):
    def test_validation(self):
        for cell in (r'spectral(\bad)', r'spectral(\memory, decay:0)',
                     r'spectral(\freeze, after:-1)', r'spectral(\morph, source:8)',
                     r'spectral(\envelope, amount:1.1)', r'spectral(\morph, source:\missing)'):
            with self.subTest(cell=cell), self.assertRaises(ValueError):
                engine([cell])

    def test_grid_entry_and_snapshot(self):
        p = engine([r'spectral(mode:\memory, source:\main, amount:1/3, decay:3)', 'rest(4)']).project
        p['song'] = dict(beatsPerBar=4, scenes={'A':[0], 'B':[]},
                         timeline=[dict(scene='A', beats=4), dict(scene='B', beats=4)],
                         entryCells={'A':{'0':r'spectral(\freeze)'}})
        e = Engine(p)
        self.assertEqual(playback_block(e, 0), 64)
        self.assertEqual(playback_block(e, 1), 1)
        events = e.advance(audio=True)
        self.assertEqual(e.spectral[0].amount, F(1, 3))
        s = Score(e)
        s.render_rate = 48000
        s.instrument_definitions(e.bindings, EXAMPLES)
        s.assign_ramp_buses(1024, 256, 2)
        requests = [decode(m) for m in s.commands(0, events)]
        self.assertEqual(sum(args[0] == 'boustroSpectralCue' for path, args in requests
                             if path == '/s_new'), 1)
        with TemporaryDirectory() as folder:
            path = Path(folder)/'state.json'
            write(path, snapshot(e))
            self.assertEqual(load(path).spectral, e.spectral)
        self.assertEqual([v.mode for v in e.advance(audio=True) if isinstance(v, Spectral)], ['off'])
        self.assertFalse(e.spectral)


@unittest.skipUnless(Path(server_binary()[0]).is_file(), 'scsynth required')
class SpectralAudio(unittest.TestCase):
    def render(self, project, block=64, beats=1):
        with TemporaryDirectory() as folder:
            path = Path(folder)/'native.wav'
            export_wav(project, EXAMPLES, path, 0, beats, 0, block_size=block)
            with wave.open(str(path)) as audio:
                return array('h', audio.readframes(audio.getnframes()))[::2]

    def test_cues_and_unity(self):
        def score(mode):
            return engine(['note(0, step:1/7, hold:1)', fr'spectral(\{mode})', 'rest(1)']).project
        for block in (1, 64, 256):
            dry = self.render(score('off'), block)
            for mode, frame in [('envelope',3429), ('freeze',5429), ('morph',None)]:
                wet = self.render(score(mode), block)
                changed = next((i for i,(x,y) in enumerate(zip(dry,wet)) if abs(x-y)>2), None)
                self.assertEqual(changed, frame, (mode, block))

    def test_frozen_take_and_memory(self):
        def take(mode):
            return self.render(engine([r'recordAudio(\loop,1)', fr'spectral(\{mode})',
                                       'note(0,step:1)', r'spectral(\off)', r'replayAudio(\loop)',
                                       'rest(1)']).project, beats=2)
        frozen, memory = take('freeze'), take('memory')
        self.assertGreater(max(frozen[20000:24000]), 500)
        self.assertGreater(max(memory[20000:24000]), 100)
        self.assertLess(max(memory[20000:24000]), max(frozen[20000:24000]))
        self.assertLessEqual(max(abs(a-b) for a,b in zip(frozen[16000:23000], frozen[40000:47000])), 2)

    def test_source_order_and_bypass(self):
        def pair(mode, amount, reverse):
            p = engine(['>', 'note(0,hold:1,step:1)'],
                       ['wait(1/2)', 'note(4,hold:1/2,step:1)']).project
            p['cells'][0]['source'] = fr'spectral(\{mode}, source:1, amount:{amount})'
            p['playheads'].append(dict(p['playheads'][0],id=1,y=1))
            if reverse:
                p['playheads'].reverse()
            return self.render(p)
        for mode in ('morph','envelope'):
            dry = pair(mode,0,False)
            wet = pair(mode,1,True)
            self.assertGreater(max(dry[4000:9000]), 1000)
            self.assertLess(max(wet[4000:9000]), 10)
            self.assertGreater(max(wet[14000:]), 500)
            self.assertEqual(wet, pair(mode,1,False))
