"""Measure source and replay pulses from a live, hardware-muted scsynth."""
from array import array
from pathlib import Path
import tempfile
import time
import wave

from boustro.core import Engine
from boustro.server import Server, Transport, bundle, message
from tests.smoke_sample_timing import FIXTURES, PROBE


def main():
    lines = [r'recordAudio(\hit, 1)', 'wait(1/4)', 'note(60,hold:1/8,step:3/4)',
             r'replayAudio(\hit)', r'replayAudio(\hit,1/2)', r'replayAudio(\hit,2)', 'stop()']
    engine = Engine(dict(version=1, tempo=240, grid=dict(width=len(lines), height=1),
                         bindings=[PROBE], cells=[dict(x=i,y=0,source=s) for i,s in enumerate(lines)]))
    server = Server(engine.bindings, FIXTURES, managed=True, block_size=32)
    try:
        rate = server.server_rate
        server.send(message('/d_recv', (FIXTURES/'boustroTimingCapture.scsyndef').read_bytes()))
        server.await_reply('/done', '/d_recv')
        server.send(message('/b_alloc', 0, 2*rate, 1))
        server.await_reply('/done', '/b_alloc')
        monitor = server.allocate()
        # Copy the stereo mix after the client's group and silence the speakers.
        server.send(bundle(None, [message('/g_new', monitor, 3, server.group),
                                  message('/s_new', server.part_input_synth, server.allocate(),
                                          1, monitor, 'scratch', 24),
                                  message('/s_new', 'boustroTimingCapture', server.allocate(),
                                          1, monitor, 'buf', 0, 'bus', 24)]))
        server.sync()
        transport = Transport(engine, server)
        transport.start()
        while transport.audible < 4.7:
            transport.pump()
            time.sleep(.002)
        server.poll()
        assert not server.errors and not transport.late and not engine.heads[0].error
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'monitor.wav'
            server.send(message('/b_write', 0, str(path.resolve()), 'WAV', 'int16', -1, 0, 0))
            server.await_reply('/done','/b_write')
            with wave.open(str(path)) as w:
                pcm = array('h',w.readframes(w.getnframes()))
        edges = [i for i in range(1,len(pcm)) if (pcm[i]>4096) != (pcm[i-1]>4096)]
        assert len(edges)==8, edges
        widths = [b-a for a,b in zip(edges[::2],edges[1::2])]
        assert all(abs(actual-rate/32*ratio)<=2 for actual,ratio in zip(widths,[1,1,.5,2])), widths
        print(f'Live {rate} Hz, pulse widths {widths} frames, {transport.late} late sends.')
    finally:
        server.close()


if __name__ == '__main__':
    main()
