"""Vocoder score semantics, stereo routing and native timing regression tests."""
from array import array
from fractions import Fraction as F
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import wave

from boustro.core import Engine, Spectral
from boustro.files import EXAMPLES, snapshot, load, write
from boustro.render import export_wav
from boustro.server import playback_block, server_binary
from boustro.vocoder import Vocoder, window
from tests.test_boustro import engine


class VocoderScore(unittest.TestCase):
    def test_invalid_patch(self):
        for args in (r'\missing',r'\fft, bands:8',r'\classic, size:256',
                     r'\classic, alternate:9',r'\fft,size:1000',r'\classic,bands:12',
                     r'\classic,attack:0',r'\classic,low:900,high:800',
                     r'\fft,smear:-1',r'\fft,source:\missing',r'\classic,amount:2',
                     r'\off,amount:1',r'\classic,mapping:\bad'):
            with self.subTest(args=args), self.assertRaises(ValueError):
                engine(['vocode('+args+')'])

    def test_entry_snapshot_and_modes(self):
        p=engine(['rest(1)',r'spectral(\memory)','rest(1)',r'vocode(\classic)','rest(2)']).project
        p['song']=dict(beatsPerBar=4, scenes={'A':[0], 'B':[]},
                       timeline=[dict(scene='A',beats=4),dict(scene='B',beats=4)],
                       entryCells={'A':{'0':r'vocode(\fft,source:\main,size:2048,shift:-4)'}})
        e=Engine(p)
        self.assertEqual(window(e),2048)
        self.assertEqual(playback_block(e,0),64)
        self.assertEqual(playback_block(e,8),8)
        self.assertEqual(e.advance(audio=True)[0].controls['shift'],-4)
        with TemporaryDirectory() as folder:
            path=Path(folder)/'snapshot.json'
            write(path,snapshot(e))
            self.assertEqual(load(path).vocoders[0].controls,e.vocoders[0].controls)
        for expected in ([(Vocoder,'off'),(Spectral,'memory')],
                         [(Spectral,'off'),(Vocoder,'classic')],[(Vocoder,'off')]):
            self.assertEqual([(type(v),v.mode) for v in e.advance(audio=True)], expected)

    def test_random_mapping_and_dynamic_window(self):
        e=engine([r'vocode(\classic,bands:8,mapping:\random,seed:41,rotate:2)','rest(1)'])
        self.assertEqual(window(e),0)
        v=e.advance(audio=True)[0]
        self.assertEqual(v.fields(48000), v.fields(48000))
        fields=v.fields(48000)
        self.assertEqual(len(set(fields[fields.index('f0')+1::2])),8)
        self.assertEqual(window(engine([r'vocode(\fft,size:[256,512][t%2])'])),4096)


@unittest.skipUnless(Path(server_binary()[0]).is_file(), 'scsynth required')
class VocoderAudio(unittest.TestCase):
    def render(self, cells, block=64, rate=48000, beats=1, start=0):
        p=engine(cells).project if isinstance(cells,list) else cells
        with TemporaryDirectory() as folder:
            path=Path(folder)/'audio.wav'
            export_wav(p,EXAMPLES,path,start,beats,0,rate=rate,block_size=block)
            with wave.open(str(path)) as f:
                return array('h',f.readframes(f.getnframes()))[::2]

    def test_compensated_bypass_and_range(self):
        for rate, block, size in [(44100,1,512),(48000,64,256),(96000,256,4096)]:
            cells=['rest(1/7)','note(0,step:1)']
            dry=self.render(cells,block,rate)
            wet=self.render([fr'vocode(\fft,size:{size},amount:0)']+cells,block,rate,start=F(1,8))
            self.assertEqual(dry[round(rate/16):],wet)

    def test_change_and_release_inside_block(self):
        dry=self.render(['note(0,step:1,hold:1)'])
        for mode in (r'\fft,size:512',r'\classic,bands:32'):
            wet=self.render(['note(0,step:1/7,hold:1)',fr'vocode({mode})',
                             'rest(2/7)',r'vocode(\off)','rest(1)'])
            self.assertEqual(next(i for i,(a,b) in enumerate(zip(wet,dry)) if abs(a-b)>3),3429)
            self.assertEqual(wet[12000:],dry[12000:])

    def test_record_and_replay_wet_signal(self):
        for mode in (r'\fft,size:1024',r'\classic,bands:64'):
            a=self.render([r'recordAudio(\x,1)',fr'vocode({mode})','note(0,step:1,hold:1/4)',
                           r'vocode(\off)',r'replayAudio(\x)','rest(1)'],beats=2)
            self.assertGreater(max(a[:6000]),500)
            self.assertEqual(a[480:22000],a[24480:46000])

    def test_donor_and_mixed_sizes(self):
        p=engine(['>','note(0,step:1/2,hold:1)','>','rest(1)'],
                 ['rest(1/2)','note(0,step:1)']).project
        p['playheads'].append(dict(p['playheads'][0],id=1,y=1))
        for first in (r'\classic,bands:8',r'\fft,size:256'):
            p['cells'][0]['source']=fr'vocode({first},source:1)'
            p['cells'][2]['source']=r'vocode(\fft,size:2048,source:1)'
            x=self.render(p)
            self.assertLess(max(map(abs,x[2500:11000])),5)
            self.assertGreater(max(x[13000:]),500)
