"""Force-quit only a silent test player and verify its supervisor and synth disappear."""

from pathlib import Path
import json
import os
import tempfile
import subprocess
import time

ROOT = Path(__file__).resolve().parents[1]


def child(pid, name=None):
    command = ["pgrep", "-P", str(pid)]
    if name:
        command += ["-x", name]
    result = subprocess.run(command, capture_output=True, text=True)
    return int(result.stdout.split()[0]) if result.stdout.strip() else None


def running(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def main():
    binary = ROOT / "dist/boustro.app/Contents/MacOS/boustro"
    with tempfile.TemporaryDirectory() as d:
        project = json.loads((ROOT / "examples/melody.json").read_text())
        project["playheads"][0]["audible"] = False
        project["bindings"][0]["file"] = str(
            binary.parents[1] / "Resources/examples" / project["bindings"][0]["file"]
        )
        path = Path(d) / "silent.json"
        path.write_text(json.dumps(project))
        player = subprocess.Popen([binary, "play", path, "--beats", "128"])
        host = synth = None
        try:
            deadline = time.monotonic() + 8
            while time.monotonic() < deadline and player.poll() is None:
                host = child(player.pid)
                synth = child(host, "scsynth") if host else None
                if synth:
                    break
                time.sleep(0.02)
            assert synth and host, "No supervised scsynth appeared"
            time.sleep(0.5)
            player.kill()
            player.wait()
            deadline = time.monotonic() + 3
            while (running(host) or running(synth)) and time.monotonic() < deadline:
                time.sleep(0.02)
            assert not running(synth) and not running(host), "Orphaned audio process"
            print(
                "Force-quit silent boustro player: both its scsynth and supervisor exited."
            )
        finally:
            if player.poll() is None:
                player.kill()
                player.wait()
            for pid in (synth, host):
                if pid and running(pid):
                    os.kill(pid, 9)


if __name__ == "__main__":
    main()
