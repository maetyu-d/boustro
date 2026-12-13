"""Compare Bell Siphon's Confluence with zero and four live JPverb returns on BlackHole."""
import json
from pathlib import Path
import statistics
import subprocess
import sys
import tempfile
import time
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "dist/boustro.app/Contents/Resources"))
from boustro.core import EffectSend, Engine, F
from boustro.effects import stock_return
from boustro.files import EXAMPLES, engine_at_section, load
from boustro.server import Server, Transport, message, server_binary


def run(count, monitor):
    path = EXAMPLES / "showcases/bell-siphon.json"
    project = load(path).project
    returns = []
    for i in range(count):
        binding = stock_return("hall")
        binding.update(id=f"hall{i}", file="../" + binding["file"], defaults={"decay": 2+i})
        returns.append(binding)
    project["effects"] = returns
    scene = Engine(project)
    scene = engine_at_section(scene, scene.song.names.index("Confluence"))
    start, end = scene.now, scene.now + 32
    for i, binding in enumerate(returns):
        h = scene.heads[(0, 6, 8, 14)[i]]
        h.sends[binding["id"]] = EffectSend(start, start, F(1,8), F(1,8), h.id, binding["id"])
    binary, args = server_binary()
    with patch("boustro.server.server_binary", return_value=(binary, [*args, "-H", "BlackHole 2ch"])):
        server = Server(scene.bindings, path.parent, managed=True, effects=scene.effects)
    observer = subprocess.Popen([monitor], stdout=subprocess.PIPE, text=True)
    try:
        assert observer.stdout.readline().strip() == "Ready"
        server.send(message("/d_recv", (ROOT/"tests/fixtures/boustroPlaybackPilot.scsyndef").read_bytes()))
        server.await_reply("/done","/d_recv")
        server.send(message("/s_new","boustroPlaybackPilot",server.allocate(),3,server.group))
        server.sync()
        player = Transport(scene, server)
        player.start()
        avg, peak = [], []
        probe = 0
        while player.audible < end:
            player.pump(until=end)
            if time.monotonic() >= probe:
                server.send(message("/status"))
                for _ in range(1024):
                    address, reply = server.receive()
                    if address == "/status.reply":
                        avg.append(reply[5])
                        peak.append(reply[6])
                        break
                    if not address:
                        break
                probe = time.monotonic() + 0.4
            time.sleep(0.002)
        observer.terminate()
        stats = json.loads(observer.communicate(timeout=5)[0])
        print(json.dumps(dict(instances=count, beats=32, sample_rate=server.server_rate,
                              block=server.processing_block, avg_cpu=statistics.mean(avg), peak_cpu=max(peak),
                              late=player.late, errors=server.errors, **stats)), flush=True)
        assert len(server.return_nodes) == count and not server.sleeping_returns
        assert not player.late and not server.errors
        assert all(not h.error for h in scene.heads.values())
        assert stats["music_peak"] > 0 and stats["pilot_frames"] >= int(32*player.spb*48000)
        assert not any(stats[k] for k in ("missing_frames","phase_errors","device_gaps","invalid_samples"))
    finally:
        if observer.poll() is None:
            observer.terminate()
            observer.communicate()
        server.close()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as d:
        monitor = Path(d)/"monitor"
        subprocess.run(["clang","-O2",str(ROOT/"tests/fixtures/playback_monitor.c"),"-framework","CoreAudio",
                        "-framework","CoreFoundation","-o",str(monitor)], check=True)
        for count in (0, 4):
            run(count, monitor)
