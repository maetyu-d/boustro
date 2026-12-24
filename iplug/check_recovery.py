"""Terminate only a dedicated test scsynth, then reconstruct in another process."""
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import os
import subprocess

app = Path(__file__).resolve().parents[1] / "dist/boustro Native.app/Contents/MacOS/boustro"
def verify(directory, flags, confirmation):
    env = dict(os.environ, BOUSTRO_RECOVERY_TEST=directory)
    env.pop("BOUSTRO_ISOLATED_TEST_PORT", None)
    for flag, label, hosts in [("--crash-test", "Server", 2), ("--recovery-test", "Disk", 1)]:
        result = subprocess.run([app, "--check", "--test-live", "--test-meter", *flags, flag, "first-reverb"],
                                env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, timeout=70)
        log = result.stdout
        if (result.returncode or confirmation not in log or "FAILURE IN SERVER" in log or "late 0" not in log
                or f"{label} recovered at frame " not in log
                or log.count("SuperCollider 3 server ready.") != hosts):
            print(log)
            raise SystemExit(f"{flag} failed ({result.returncode})")
        if label == "Server":
            checkpoint = json.loads((Path(directory) / "performance.json").read_text())
            if checkpoint["frame"] <= 0 or checkpoint["nativeSnapshotVersion"] != 1:
                raise SystemExit("Invalid disk recovery file")
            # Remember the exact frame from the previous app's checkpoint.
            expected = checkpoint["frame"]
        elif f"Disk recovered at frame {expected} " not in log:
            raise SystemExit("Recovered position does not match checkpoint")
        print(confirmation, log.strip().splitlines()[-1], flush=True)


for flags, confirmation in [
    ([], ""),
    (["--unit-test"], "Galdr exact 2 · differences 0"),
    (["--diffuse-state"], "NHHall histories 1"),
    (["--hall-state"], "JPverb histories 1"),
    (["--fft-state"], "Spectral histories "),
    (["--room-state"], "Large buffers restored 3"),
    (["--echo-state"], "Large buffers restored 2"),
    (["--modal-state"], "Resonator exact 1 · differences 0"),
    (["--tape-state"], "Tape exact 2 · differences 0"),
    (["--gutter-state"], "Gutter exact 1 · differences 0"),
]:
    with TemporaryDirectory() as folder:
        verify(folder, flags, confirmation)
