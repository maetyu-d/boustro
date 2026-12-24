import argparse
import json
import time
import sys
from dataclasses import asdict
from pathlib import Path
from .files import DEMOS, EXAMPLES, load
from .server import playback_block, LIVE_BLOCK_SIZES, AUTO_LIVE_BLOCK, Transport, Server


def main():
    if sys.argv[1:] == ["--iplug-check"] and (Path(__file__).parent / "graphics/verify.py").exists():
        from .graphics.verify import verify
        return verify()
    if sys.argv[1:2] == ["--audio-host"]:
        from .audio_host import supervise

        sys.exit(supervise(sys.argv[2:]))
    p = argparse.ArgumentParser(prog="boustro")
    p.add_argument(
        "mode", choices=["trace", "editor", "play"], nargs="?", default="editor"
    )
    p.add_argument(
        "project",
        type=Path,
        nargs="?",
        default=EXAMPLES / DEMOS[0][1],
    )
    p.add_argument("--beats")
    p.add_argument("--controls", action="store_true", help="include sounding-voice control changes in the trace")
    p.add_argument("--connect", type=int, metavar="PORT")
    p.add_argument("--scsynth")
    p.add_argument("--block-size", type=int, choices=LIVE_BLOCK_SIZES,
                   help="private scsynth processing block in samples (default: automatic by instrument)")
    a = p.parse_args()
    if a.connect and a.block_size is not None:
        p.error("--block-size applies to a private server")
    block_size = a.block_size or AUTO_LIVE_BLOCK
    if a.mode == "editor":
        from .editor import launch

        launch(a.project, block_size=a.block_size)
        return
    from fractions import Fraction

    e = load(a.project)
    end = Fraction(a.beats) if a.beats else (e.song.end if e.song else Fraction(4))
    if e.song:
        end = min(end, e.song.end)
    if a.mode == "trace":
        while e.next_due() is not None and e.next_due() < end:
            for event in e.advance(audio=a.controls):
                print(json.dumps(asdict(event), default=str))
    else:
        s = Server(
            e.bindings, a.project.parent, a.connect or 57110, not a.connect, a.scsynth, block_size=playback_block(e, block_size), effects=e.effects
        )
        try:
            t = Transport(e, s)
            t.start()
            while t.audible < float(end):
                t.pump(until=None if e.song and end == e.song.end else end)
                time.sleep(0.003)
            if e.song and end == e.song.end:
                # Let released voices report their own end before closing the group.
                deadline = time.monotonic() + 10
                while s.live and time.monotonic() < deadline:
                    s.poll()
                    time.sleep(0.01)
        finally:
            s.close()
    for h in e.heads.values():
        if h.error:
            p.exit(1, h.error + "\n")


if __name__ == "__main__":
    main()
