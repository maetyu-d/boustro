"""Relocate the app, launch its native window and observe its bundled server over OSC."""

import json
import os
from pathlib import Path
import shlex
import socket
import subprocess
import tempfile
import time

from boustro.server import MANAGED_START_SECONDS, decode, message

ROOT = Path(__file__).resolve().parents[1]


def window_check():
    """Compile the window check once; reuse it until its source changes."""
    source = ROOT / "tests/macos_window.swift"
    cache = ROOT / "build/macos"
    binary = cache / "macos_window"
    if not binary.exists() or binary.stat().st_mtime <= source.stat().st_mtime:
        cache.mkdir(parents=True, exist_ok=True)
        subprocess.run(["xcrun", "swiftc", "-module-cache-path", cache / "swift-cache",
                        source, "-o", binary], check=True)
    return binary


def check_audio(binary, scratch, env):
    examples = binary.parents[1] / "Resources/examples"
    project = json.loads((examples / "first-steps.json").read_text())
    binding = project["bindings"][0]
    binding["defaults"]["amp"] = 0
    binding["file"] = str(examples / binding["file"])
    fixture = scratch / "silent-melody.json"
    fixture.write_text(json.dumps(project))
    with subprocess.Popen(
        [binary, "play", fixture, "--beats", "8"],
        cwd=scratch,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    ) as player:
        try:
            # Allow the app's full startup limit plus playback; the loops end as soon as it exits.
            deadline = time.monotonic() + MANAGED_START_SECONDS + 10
            while time.monotonic() < deadline:
                children = subprocess.run(
                    ["pgrep", "-P", str(player.pid)],
                    capture_output=True,
                    text=True,
                )
                if children.returncode == 0:
                    host = children.stdout.split()[0]
                    synths = subprocess.run(
                        ["pgrep", "-P", host, "-x", "scsynth"],
                        capture_output=True,
                        text=True,
                    )
                    if not synths.stdout.strip():
                        time.sleep(0.025)
                        continue
                    child = synths.stdout.split()[0]
                    args = subprocess.check_output(
                        ["ps", "-p", child, "-o", "command="], text=True
                    )
                    helper = binary.parents[1] / "Helpers/boustroAudio.app/Contents"
                    assert str(helper / "MacOS/scsynth") in args, args
                    assert str(helper / "Resources/plugins") in args, args
                    port = int(shlex.split(args)[shlex.split(args).index("-u") + 1])
                    break
                if player.poll() is not None:
                    raise RuntimeError(player.stdout.read())
                time.sleep(0.025)
            else:
                raise RuntimeError("bundled scsynth did not start")

            starts, ends = set(), set()
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as client:
                client.connect(("127.0.0.1", port))
                client.settimeout(0.1)
                subscribed = False
                while time.monotonic() < deadline and player.poll() is None:
                    if not subscribed:
                        client.send(message("/notify", 1))
                    try:
                        packet = client.recv(65535)
                    except (socket.timeout, ConnectionRefusedError):
                        continue
                    path, values = decode(packet)
                    assert path != "/fail", values
                    if path == "/done" and values[0] == "/notify":
                        subscribed = True
                    if path in ("/n_go", "/n_end") and values[4] == 0:
                        (starts if path == "/n_go" else ends).add(values[0])
            output, _ = player.communicate(timeout=5)
            assert player.returncode == 0 and len(starts & ends) >= 4, output
            print(
                f"Bundled scsynth started and released {len(starts & ends)} observed synths"
            )
        finally:
            if player.poll() is None:
                player.terminate()


def main():
    original = ROOT / "dist/boustro.app"
    with tempfile.TemporaryDirectory(prefix="boustro relocation ") as tmp:
        directory = Path(tmp)
        app = directory / original.name
        subprocess.run(["ditto", original, app], check=True)
        subprocess.run(["codesign", "--verify", "--deep", "--strict", app], check=True)
        binary = app / "Contents/MacOS/boustro"
        env = dict(
            os.environ,
            PATH="/usr/bin:/bin",
            PYTHONHOME="/nonexistent",
            PYTHONPATH="/nonexistent",
        )
        result = subprocess.check_output(
            [binary, "trace", "--beats", "8"], env=env, cwd=tmp
        )
        assert [
            int(json.loads(line)["degree"]) for line in result.splitlines()
        ] == [0, 2, 4, 4, 2, 1, 0]
        subprocess.run([window_check(), app], check=True)
        check_audio(binary, directory, env)
        subprocess.run(["codesign", "--verify", "--deep", "--strict", app], check=True)


if __name__ == "__main__":
    main()
