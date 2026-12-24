"""Compare stereo recording through live allocation to preallocated playback."""
import base64
import math
import os
from pathlib import Path
import re
import struct
import subprocess
import sys

root = Path(__file__).resolve().parents[1]


def capture(shared, grow):
    env = dict(os.environ, BOUSTRO_COMPARE_GROWTH="1")
    env.pop("BOUSTRO_GROW_LARGE", None)
    if shared:
        command = [sys.executable, "-Bu", "iplug/check_shared.py", "--large-shared-bank"]
        if grow:
            env["BOUSTRO_GROW_LARGE"] = "1"
    else:
        command = ["dist/boustro Native.app/Contents/MacOS/boustro",
                   "--check", "--large-private-bank", "--test-meter", "--mix-test"]
        if grow:
            command.append("--grow-large")
        command.extend(["--test-import", root / "examples/synthdefs/boustroTone.scsyndef"])
    run = subprocess.run(command, cwd=root, env=env, stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE, timeout=90)
    log = run.stdout + b"\n" + run.stderr
    data = re.search(rb"GrowthPCM ([A-Za-z0-9+/=]+)", log)
    if run.returncode or not data:
        raise RuntimeError((run.returncode, log[-1200:]))
    if not shared:
        assert b"Private output matched continuous growth capture" in log
    if grow and not shared:
        assert b"Grew rolling bank 128 to 520" in log
    pcm = base64.b64decode(data[1], validate=True)
    assert len(pcm) == 60000 * 8, (len(pcm), log[data.end():data.end()+120])
    for start in range(0, 60000, 480):
        block = struct.unpack_from(">960f", pcm, start * 8)
        assert all(map(math.isfinite, block))
        assert all(max(map(abs, block[channel::2])) > 1e-5 for channel in range(2)), start
    return pcm


if __name__ == "__main__":
    for shared in (False, True):
        mode = "shared" if shared else "private"
        reference = capture(shared, False)
        live = capture(shared, True)
        if live != reference:
            errors = [i // 8 for i, (a, b) in enumerate(zip(reference, live)) if a != b]
            raise AssertionError((mode, len(set(errors)), errors[0], errors[-1]))
        print(mode, "matched 60000 stereo recording and output frames across 128 to 520 slots")
