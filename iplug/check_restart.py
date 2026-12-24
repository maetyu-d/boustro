"""Exercise a disk checkpoint in two independent native app processes."""
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

app = Path(__file__).resolve().parents[1] / "dist/boustro Native.app/Contents/MacOS/boustro"
with TemporaryDirectory() as folder:
    env = dict(os.environ, BOUSTRO_RESTART_TEST=str(Path(folder) / "take.json"))
    env.pop("BOUSTRO_ISOLATED_TEST_PORT", None)
    for flags, checks in [
        ([], ["Checkpoint saved for relaunch"]),
        (["--read-checkpoint"], ["restored buffers byte for byte", "stereo peaks", "late 0"]),
    ]:
        run = subprocess.run([app, "--check", "--test-live", "--test-meter", "--archive-test",
                              *flags, "three-speeds"], env=env, text=True, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, timeout=90)
        if run.returncode or "FAILURE IN SERVER" in run.stdout or any(c not in run.stdout for c in checks):
            print(run.stdout)
            raise SystemExit(f"Restart check failed ({run.returncode})")
        print(run.stdout.strip().splitlines()[-1], flush=True)
