from array import array
import tempfile
import wave
import unittest
from fractions import Fraction as F
from pathlib import Path

from boustro.sampling import AudioReplay, AudioTake
from tests.test_boustro import engine
from tests.smoke_sample_timing import PROBE, render
from boustro.server import server_binary
from boustro.render import export_wav


class AudioSampling(unittest.TestCase):
    def test_shared_take_and_duration(self):
        e = engine([r'recordAudio(\riff, 2)', 'note(0,step:2)', 'stop()'],
                   ['wait(2)', r'replayAudio(\riff, duration:1/2)', r'replayAudio(\riff, beats:4)', 'stop()'])
        e.add_head(0, 1, 'right', 'main', 'glass', True)
        take, note = e.advance(audio=True)
        self.assertIsInstance(take, AudioTake)
        self.assertEqual(note.beat, 0)
        for start, duration in [(2, 1), (3, 4)]:
            replay, = e.advance(audio=True)
            self.assertEqual(replay, AudioReplay(take, 1, start, duration))
        self.assertEqual(e.next_due(), 7)

    def test_invalid_record_and_replay(self):
        for command in [r'recordAudio(\x,0)', r'replayAudio(\x,-1)', 'replayAudio(12)', r'replayAudio(\x, speed:0)', r'replayAudio(\x, speed:2, beats:1)', r'replayAudio(\x, duration:1, beats:1)']:
            with self.assertRaises(ValueError):
                engine([command])
        for setup, error in [('wait(1)', 'no recording'), (r'recordAudio(\x,2)', 'still recording')]:
            e = engine([setup, r'replayAudio(\x)'])
            while e.next_due() is not None:
                e.advance()
            self.assertIn(error, e.heads[0].error)

    @unittest.skipUnless(Path(server_binary()[0]).is_file(), "scsynth needed for audio measurement")
    def test_decimal_speed_matches_reciprocal_duration(self):
        with tempfile.TemporaryDirectory() as tmp:
            for speed, duration in [("1.5", "2/3"), ("0.8", "5/4")]:
                prefix = [r'recordAudio(\hit,1)', 'wait(1/4)', 'note(60,hold:1/8,step:3/4)']
                def pcm(arg):
                    return render(Path(tmp), PROBE, prefix + [fr'replayAudio(\hit,{arg})', 'stop()'],
                                  48000, 32, end=3)[24000:]
                actual = pcm('speed:'+speed)
                self.assertGreater(max(actual), 0)
                self.assertEqual(actual, pcm('duration:'+duration))

    def test_new_recording_preserves_active_readers_and_recovers_space(self):
        from boustro.sampling import SampleBank
        bank = SampleBank()
        first = bank.record('hook', 0, F(4), 120)
        bank.busy_until[first] = 12
        second = bank.record('hook', 4, F(4), 120)
        self.assertGreaterEqual(second.offset_ms, first.offset_ms + first.extent_ms)
        with self.assertRaisesRegex(ValueError, 'memory full'):
            bank.record('hook', 5, F(200), 120)
        self.assertIs(bank.named['hook'], second)
        third = bank.record('hook', 12, F(4), 120)
        self.assertEqual(third.offset_ms, first.offset_ms)

    @unittest.skipUnless(Path(server_binary()[0]).is_file(), "scsynth needed for audio measurement")
    def test_pcm_replay_at_three_speeds(self):
        # Non-block-aligned start, asymmetric pulse and silence. Exact frame-by-frame
        # comparison catches wrong tap order, shifted playback and wrong rate.
        rate = 48000
        frame = F(2, rate)
        commands = [f'wait({53*frame})', fr'recordAudio(\hit,{160*frame})',
                    f'wait({36*frame})', f'note(60,hold:{24*frame},step:{124*frame})',
                    r'replayAudio(\hit)', r'replayAudio(\hit,1/2)', r'replayAudio(\hit,2)', 'stop()']
        with tempfile.TemporaryDirectory() as tmp:
            for block in (1, 32):
                pcm = render(Path(tmp), PROBE, commands, rate, block, end=850*frame)
                original = pcm[53:213]
                self.assertEqual(max(original), 8192)
                self.assertEqual(pcm[213:373], original, block)
                self.assertEqual(pcm[373:453], original[::2], block)
                self.assertEqual(pcm[453:773:2], original, block)
                self.assertEqual(max(pcm[773:]), 0, block)

    @unittest.skipUnless(Path(server_binary()[0]).is_file(), "scsynth needed for audio measurement")
    def test_recaptures_stereo_playback_after_part_gain(self):
        # Hard-route the probe to the right channel. Record its replay through
        # a -6 dB strip and compare both captured channels against the master.
        binding = dict(PROBE, controls={"bus": {"control": "out"}})
        cells = [r'recordAudio(\dry,1/2)', 'note(60,bus:1,hold:1/8,step:1/2)',
                 'gain(-6)', r'recordAudio(\quiet,1/2)', r'replayAudio(\dry)',
                 'gain(0)', r'replayAudio(\quiet,beats:1/4)', 'stop()']
        project = dict(version=1, tempo=120, grid=dict(width=len(cells), height=1),
                       bindings=[binding], cells=[dict(x=x,y=0,source=c) for x,c in enumerate(cells)])
        with tempfile.TemporaryDirectory() as tmp:
            path = export_wav(project, tmp, Path(tmp)/'mix.wav', 0, F(5,4), tail=0)
            with wave.open(str(path)) as w:
                pcm = array('h', w.readframes(w.getnframes()))
        self.assertEqual(max(map(abs,pcm[::2])), 0)
        right = pcm[1::2]
        self.assertAlmostEqual(right[12500], right[500] * 10**(-6/20), delta=1)
        self.assertEqual(right[24000:], right[12000:24000:2])
