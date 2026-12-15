import tempfile
import unittest
from fractions import Fraction as F
from pathlib import Path

from tests.test_boustro import engine
from tests.smoke_sample_timing import render, PROBE
from boustro.server import server_binary


def play(e, end=8, audio=False):
    events = []
    while e.next_due() is not None and e.next_due() < end:
        events.extend(e.advance(audio=audio))
        for h in e.heads.values():
            if h.error:
                raise ValueError(h.error)
    return events


class Composition(unittest.TestCase):
    def test_chop(self):
        e = engine([r'recordAudio(\x,1)', 'wait(1)', r'chop(\x,2,[1,0,1],1/4)',
                    r'replayAudio(\x,from:1/4,to:3/4,hits:2,speed:-1)', 'stop()'])
        result = play(e,audio=True)[1:]
        self.assertEqual([v.left for v in result], [F(1,2),0,F(1,2),F(1,4),F(1,4)])
        self.assertEqual([v.start for v in result], [1,F(5,4),F(3,2),F(7,4),2])
        self.assertTrue(result[-1].reverse)

    @unittest.skipUnless(Path(server_binary()[0]).is_file(), "requires scsynth")
    def test_reverse_pcm(self):
        f = F(2,48000)
        cells = [fr'recordAudio(\hit,{160*f})', f'wait({36*f})',
                 f'note(60,hold:{24*f},step:{124*f})',
                 r'replayAudio(\hit,speed:-1)', r'replayAudio(\hit,slice:0,slices:2)', 'stop()']
        with tempfile.TemporaryDirectory() as d:
            for block in (1,32):
                a = render(Path(d),PROBE,cells,48000,block,end=440*f)
                self.assertEqual(max(a),8192)
                self.assertEqual(a[160:320],a[:160][::-1])
                self.assertEqual(a[320:400],a[:80])

    def test_groove(self):
        e = engine([r'groove(\s,swing:0.6)',r'useGroove(\s)', 'note(0,hits:4,step:1)', 'note(1)', 'stop()'])
        self.assertEqual([v.beat for v in play(e)],[0,F(3,10),F(1,2),F(4,5),1])

    def test_patterns(self):
        e = engine([r'p=pattern([1,2,3]).rotate(1).every(2,\reverse)']+['note(p.next())']*6+['stop()'])
        self.assertEqual([v.degree for v in play(e)], [2,3,1,1,3,2])

    def test_modulation(self):
        e = engine([r'mod(\a,triangle(2))', r'modulate(\amp,\a,0,1)', 'note(a,step:1,hold:2)', 'note(a)', r'unmod(\amp)', 'stop()'])
        result = play(e,audio=True)
        self.assertEqual([v.degree for v in result if hasattr(v,'degree')],[0,1])
        self.assertFalse(e.automation)

    def test_functions_of_key(self):
        e = engine([r'scale(\major)',r'chord(\Imaj7)',r'chord(\ivMinor)',r'chord(\VofV)',r'chord(\bVIImaj7)','stop()'])
        e.bindings['glass']['pitch'] = dict(mode='midi',control='freq')
        self.assertEqual([v.degree for v in play(e)], [60,64,67,71,65,68,72,62,66,69,70,74,77,81])

    def test_relationship(self):
        e = engine(['note(3,hits:2,step:1)','stop()'],
                   [r'when(0,\onset,{note(triggerDegree+4)})','wait(2)','stop()'])
        e.add_head(0,1,'right','main','glass',True)
        self.assertEqual([v.degree for v in play(e)],[3,7,3,7])

    def test_paths_and_split(self):
        e = engine([r'flow(cell(0,1),path:[\right,\down],cells:3,beats:2,transpose:7)','stop()'],
                   ['note(0)','note(1)'], ['stop()','note(2)'])
        self.assertEqual([(v.degree,v.semitones) for v in play(e)],[(0,7),(1,7),(2,7)])
        e = engine([r'splitFlow([\left,\right],beats:1,cells:1)','note(1)','stop()','note(2)'])
        self.assertEqual([(v.degree,v.beat) for v in play(e)],[(2,0),(1,0),(1,1)])

    def test_development(self):
        e = engine(['note(light,step:1)'])
        p = e.project
        p['song'] = dict(beatsPerBar=4,scenes={'A':[0],'B':[0]},
            entryCells={'A':{'0':'evolve(light:[0,4])'},'B':{'0':r'section(\B,inherit:\A,transpose:2,density:2)'}},
            timeline=[dict(scene='A',beats=2),dict(scene='B',beats=2)])
        result = play(type(e)(p))
        self.assertEqual([v.degree for v in result],[0,2,0,0,2,2])
        self.assertEqual(result[-1].semitones,2)

    def test_definitions(self):
        e = engine(['x=2','riff(4,1/3)','note(x)','stop()', 'def riff(x,timing) {note(x+1,step:timing)}'])
        self.assertEqual([(v.degree,v.beat) for v in play(e)],[(5,0),(2,F(1,3))])
        with self.assertRaises(ValueError):
            play(engine(['def recurse() { recurse() }','recurse()']))

    def test_random(self):
        for command,expected in [
            ('choose([1,3],weights:[0,1])',[3]*4),
            ('walk(min:0,max:2,step:2,seed:0)',[2,0,2,0]),
            (r'markov(\p,[[1,2],[2,1]])',[2,1,2,1])]:
            e = engine(['note('+command+')'])
            self.assertEqual([v.degree for v in play(e,1)],expected)

    def test_snapshot(self):
        from boustro.files import load, snapshot, write
        e = engine(['p=pattern([1,2,3])',r'groove(\g,swing:0.57)',r'useGroove(\g)',
                    r'mod(\m,sine(4))','evolve(over:2,l:[1,3])',
                    'note(p.next())','note(p.next())','note(0,amp:(l+m)/5)','stop()'])
        e.advance()
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)/'state.json'
            write(path,snapshot(e))
            self.assertEqual(play(e),play(load(path)))

    def test_attraction(self):
        e = engine([r'scale(\major)',r'm=attract(63,\I)',r'chord(\V9b9,pedal:36,common:true)','stop()'])
        e.bindings['glass']['pitch'] = dict(mode='midi',control='freq')
        self.assertEqual([v.degree for v in play(e)],[36,67,71,74,77,80])
        self.assertEqual(e.heads[0].locals['m'],64)

    def test_merge(self):
        e = engine([r'splitFlow([\right,\left],beats:1,cells:2,collision:\merge)','note(1)','note(2)','note(3)'])
        self.assertEqual([v.degree for v in play(e,1)],[1,3,2])

    def test_shorthand(self):
        e = engine(['flow(right,cells:1,beats:1,reverse:true)','stop()','note(2)'])
        self.assertEqual([v.degree for v in play(e)], [2])
        e = engine(['flow(path:[right,down],cells:2,beats:1)','note(1)','note(3)'])
        self.assertEqual([v.degree for v in play(e,1)], [1,3])

    def test_limits(self):
        for cell in [r'replayAudio(\t,slice:4,slices:4)',r'chop(\t,8,[],1/2)',
                     r'replayAudio(\t,from:0.8,to:0.7)',r'replayAudio(\t,hits:300)']:
            with self.assertRaises(ValueError):
                engine([cell])

    def test_respond_and_read(self):
        e = engine(['note(2,step:1,hold:1)','stop()'],
                   [r'follow(0,transpose:3)', 'wait(1)',r'follow(\off)',
                    r'note(last(0,\degree)+density(0,beats:2)*2)','stop()'])
        e.add_head(0,1,'right','main','glass',True)
        self.assertEqual([(v.degree,v.semitones) for v in play(e)],[(2,0),(2,3),(3,0)])

    def test_fork_restore(self):
        from boustro.files import load,snapshot,write
        e = engine(['splitFlow([right,left],beats:1,cells:2)','note(0)','note(1)','note(2)','note(3)'])
        e.advance()
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)/'fork.json'
            write(path,snapshot(e))
            self.assertEqual(play(e,2),play(load(path),2))
