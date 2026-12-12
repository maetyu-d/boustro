"""Capture two ratchets from the packaged live server on an internal audio bus."""
from array import array
from fractions import Fraction as F
from pathlib import Path
import json
import tkinter as tk
import sys
import tempfile
import time
import wave

ROOT = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / "dist/boustro.app/Contents/Resources"))
from boustro.editor import Editor
from boustro.core import Engine
from boustro.files import EXAMPLES, load
from boustro.server import Server, bundle, message


def check_shared_ramp(owner, synth):
    b = dict(id="probe", synthDef=synth, file=str(ROOT / "tests/fixtures" / (synth + ".scsyndef")),
             pitch=dict(mode="midi", control="freq"), policy="gated",
             gate=dict(control="gate", start=1, release=0),
             controls=dict(level={}, outputBus=dict(control="out")), defaults=dict(level=0, outputBus=24))
    client = Server({"probe": b}, ROOT, port=owner.port)
    try:
        assert client.single_sample and client.server_rate == owner.server_rate
        assert client.free_buses and set(client.free_buses).isdisjoint(owner.free_buses)
        assert client.free_audio_buses and set(client.free_audio_buses).isdisjoint(owner.free_audio_buses)
        sample = F(2, client.server_rate)
        lines = ["emit(60,hold:1)", f"wait({16000*sample})",
                 rf"ramp(\level,from:0,to:1/2,beats:{16*sample})", f"wait({16*sample})",
                 rf"ramp(\level,to:0,beats:{16*sample})", "wait(2)"]
        e = Engine(dict(version=1, tempo=120, grid=dict(width=len(lines), height=1), bindings=[b],
                        cells=[dict(x=i,y=0,source=c) for i,c in enumerate(lines)]))
        client.send(message("/b_alloc", 1, 32000, 1))
        client.await_reply("/done", "/b_alloc")
        with tempfile.TemporaryDirectory() as folder:
            project = Path(folder) / "ui-timing.json"
            project.write_text(json.dumps(e.project, default=str))
            root = tk.Tk()
            ui = Editor(root, project)
            ui.server = ui.t.server = client
            ui.count_in.set(False)
            root.update_idletasks()
            try:
                # Place the recorder after all voices in this client's group.
                client.send(message("/s_new", "boustroTimingCapture", client.allocate(), 3,
                                    client.group, "buf", 1, "bus", 24))
                ui.play()
                ui.submit([(5, 0, "wait(3)")])
                for width in (1030, 1080, 1010):
                    root.geometry(f"{width}x700")
                    root.update_idletasks()
                    ui.draw()
                time.sleep(0.8)  # Eight lookahead windows without another Tk callback.
                ui.t.stop_worker()
                ui.t.pump()
                assert not ui.e.heads[0].error and not ui.t.late and not client.coarse_ramps
            finally:
                ui.pause()
                ui.audition.close()
                ui.exporter.close()
                root.destroy()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ramp.wav"
            client.send(message("/b_write", 1, str(path.resolve()), "WAV", "int16", -1, 0, 0))
            client.await_reply("/done", "/b_write")
            with wave.open(str(path)) as stream:
                pcm = array("h", stream.readframes(stream.getnframes()))
        levels = [v for v in pcm if v]
        assert levels == [1024*i for i in (*range(1,17), *range(15,0,-1))], levels[:40]
        assert max(i for i,v in enumerate(pcm) if v) - min(i for i,v in enumerate(pcm) if v) == 30
        print(f"Connected {synth} at {client.server_rate} Hz: 16-sample rise and fall, every PCM level exact")
    finally:
        client.send(message("/b_free", 1))
        client.await_reply("/done", "/b_free")
        client.close()


def main():
    b = load(EXAMPLES / "acid-techno.json").bindings["accent303"]
    # Route the actual stock graph to an internal bus in this private server.
    b["controls"]["outputBus"] = {"control": "out"}
    b["defaults"]["outputBus"] = 16
    s = Server({b["id"]: b}, EXAMPLES, managed=True)
    try:
        rate = s.server_rate
        assert rate and s.single_sample
        s.seconds_per_beat = F(1, 2)
        sample = F(2, rate)
        first, gap = rate // 12 + 7, rate // 32
        burst = f"note(48,step:{8*sample},hits:8,hit:1,amp:[0.8,0,0.8,0,0.8,0,0.8,0])"
        lines = [f"note(41,amp:0,step:{first*sample})", burst, f"note(41,amp:0,step:{(gap-8)*sample})",
                 burst, "note(41,amp:0,step:2)"]
        e = Engine(dict(version=1, tempo=120, grid=dict(width=len(lines), height=1), bindings=[b],
                        cells=[dict(x=i,y=0,source=c) for i,c in enumerate(lines)]))
        fixture = ROOT / "tests/fixtures/boustroTimingCapture.scsyndef"
        s.send(message("/d_recv", fixture.read_bytes()))
        s.await_reply("/done", "/d_recv")
        s.send(message("/b_alloc", 0, rate//4, 1))
        s.await_reply("/done", "/b_alloc")
        origin = time.time() + 0.3
        while e.next_due() < 1:
            events = e.advance(audio=True)
            assert not e.heads[0].error
            s.dispatch(e.now, events, origin + float(e.now/2))
            if e.now == 0:
                # Run the recorder after the persistent 303 in synth order.
                s.send(bundle(origin+0.01, [message("/s_new", "boustroTimingCapture", s.allocate(), 1, s.group)]))
        time.sleep(max(0, origin+0.35-time.time()))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "internal.wav"
            s.send(message("/b_write", 0, str(path.resolve()), "WAV", "int16", -1, 0, 0))
            s.await_reply("/done", "/b_write")
            with wave.open(str(path)) as stream:
                values = array("h", stream.readframes(stream.getnframes()))
        on = [i for i,value in enumerate(values) if value != 0]
        assert len(on) == 8, on[:20]
        for hits in (on[:4], on[4:]):
            assert [i-hits[0] for i in hits] == [0, 2, 4, 6], hits
        print(f"Live internal bus at {rate} Hz, attack frames {on}, group spacing {on[4]-on[0]} (score {gap})")
        for synth in ("boustroPlainLevel", "boustroPlainAudio"):
            check_shared_ramp(s, synth)
    finally:
        s.close()


if __name__ == "__main__":
    main()
