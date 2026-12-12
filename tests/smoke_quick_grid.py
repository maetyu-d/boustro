"""Run the packaged Metal Grid through a complete score with a 48 kHz continuity pilot."""
import argparse
import json
from pathlib import Path
import statistics
import subprocess
import sys
import tempfile
import time
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
RES = ROOT/"dist/boustro Grid.app/Contents/Resources"
sys.dont_write_bytecode = True
sys.path.insert(0, str(RES))
from PySide6.QtCore import QEventLoop, Qt, QTimer
from PySide6.QtQuick import QQuickItem
from quick_grid.app import create_window
from boustro.server import message, server_binary


def run(index, cap, output):
    app, qml, score = create_window()
    window = qml.rootObjects()[0]
    frames = []
    errors = []
    qml.warnings.connect(lambda items: errors.extend(x.toString() for x in items))
    window.frameSwapped.connect(lambda: frames.append(time.perf_counter()), Qt.QueuedConnection)
    score.openScore(index)
    assert window.property("song") and score.e.w == window.property("cols")
    assert window.rendererInterface().graphicsApi().name == "Metal"
    target = min(cap or float("inf"), float(score.e.song.end))
    original_text = window.property("committed")
    field = window.findChild(QQuickItem, "scoreField")
    code = window.findChild(QQuickItem, "cellCode")
    outdir = Path(output)
    outdir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        monitor = Path(tmp)/"monitor"
        subprocess.run(["clang","-O2",str(ROOT/"tests/fixtures/playback_monitor.c"),"-framework","CoreAudio",
                        "-framework","CoreFoundation","-o",str(monitor)],check=True)
        observer = subprocess.Popen([monitor],stdout=subprocess.PIPE,text=True)
        try:
            assert observer.stdout.readline().strip()=="Ready"
            binary, opts = server_binary()
            with patch("boustro.server.server_binary",return_value=(binary,[*opts,"-H","BlackHole 2ch"])):
                score.connect_audio()
            server=score.server
            assert server is not None
            server.send(message("/d_recv",(ROOT/"tests/fixtures/boustroPlaybackPilot.scsyndef").read_bytes()))
            server.await_reply("/done","/d_recv")
            server.send(message("/s_new","boustroPlaybackPilot",server.allocate(),3,server.group))
            server.sync()
            score.play()
            assert score.transport.playing
            # Run the normal UI handlers; preserve the musical instructions.
            cycles=0
            edited=False
            captured=False
            restored=False
            curve_images=set()
            last=0.0
            deadline=time.monotonic()+target*60/score.e.tempo+20

            loop=QEventLoop()

            def sample():
                nonlocal cycles,edited,last,captured,restored
                try:
                    beat=score.transport.audible
                    if time.monotonic()>deadline or (not score.transport.playing and beat<target):
                        raise RuntimeError("Transport stopped before the target beat")
                    if beat>=target:
                        timer.stop()
                        loop.exit(0)
                        return
                    if beat>1 and not captured:
                        assert window.grabWindow().save(str(outdir/("grid-"+str(index)+".png")))
                        captured=True
                    if index==0:
                        for threshold, curve in ((4,"accelerating"),(12,"decelerating")):
                            if beat>=threshold and curve not in curve_images:
                                window.fit()
                                app.processEvents()
                                assert window.grabWindow().save(str(outdir/(curve+".png")))
                                curve_images.add(curve)
                    if time.monotonic()-last>=1.5:
                        last=time.monotonic()
                        window.setProperty("inspectorWidth",240 if cycles%2 else 305)
                        window.resize(1170 if cycles%2 else 1220,740 if cycles%2 else 700)
                        if cycles%2: window.fit()
                        else: window.zoomAt(1.45, field.width()*.5,field.height()*.5)
                        if beat>2 and not edited:
                            window.selectAt(0,0)
                            code.setProperty("text","transpose(0, { "+original_text+" })")
                            assert window.property("dirty") and score.commit(code.property("text"))
                            window.setProperty("committed",code.property("text"))
                            edited=True
                        elif edited and not restored:
                            assert "transpose" in str(score.e.grid[(0,0)])
                            assert score.commit(original_text)
                            restored=True
                        cycles+=1
                except Exception as exc:
                    errors.append(repr(exc))
                    timer.stop()
                    loop.exit(1)
            timer=QTimer()
            timer.timeout.connect(sample)
            timer.start(50)
            frames.clear()
            result=loop.exec()
        finally:
            observer.terminate()
            wave=json.loads(observer.communicate(timeout=5)[0])
            score.close()
    intervals=sorted((y-x)*1000 for x,y in zip(frames,frames[1:]))
    fps=(len(frames)-1)/(frames[-1]-frames[0]) if intervals else 0
    report=dict(score=score.index,beat=target,cycles=cycles,edited=edited,restored=restored,metal=True,fps=round(fps,2),
                median_ms=round(statistics.median(intervals),2) if intervals else 0,
                p95_ms=round(intervals[int(.95*len(intervals))],2) if intervals else 0,
                late=score.transport.late,errors=errors[:8],**wave)
    print(json.dumps(report),flush=True)
    (outdir/f"grid-{index}.json").write_text(json.dumps(report,indent=2))
    return result or int(bool(errors or not restored or score.transport.late or wave["music_peak"]<=0 or
                              wave["pilot_frames"] < target*60/score.e.tempo*48000-1 or
                              any(wave[k] for k in ("missing_frames","phase_errors","invalid_samples","device_gaps"))))


if __name__ == "__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("score",type=int,choices=(0,1,2))
    cli.add_argument("--beats",type=float)
    cli.add_argument("--output",default="build/quick-grid-check")
    args=cli.parse_args()
    sys.exit(run(args.score,args.beats,args.output))
