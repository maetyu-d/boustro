"""Exercise native playback using a final stereo meter that replaces speaker output with silence."""
from pathlib import Path
import json
import subprocess
import sys

ROOT = Path(__file__).resolve().parent.parent
BINARY = ROOT / "dist/boustro Native.app/Contents/MacOS/boustro"
CATALOG = json.loads((ROOT / "iplug/catalog.json").read_text())
names = [Path(path).stem for _, group in CATALOG for _, path, _ in group]
wanted = sys.argv[1:] or names
if set(wanted) - set(names):
    raise SystemExit("Pass example filenames without .json")
if not (BINARY.parent.parent / "Resources/boustroTestMonitor.scsyndef").exists():
    raise SystemExit("Rebuild with the test meter before running this check")


def check(*args):
    result = subprocess.run([BINARY, "--check", *args], timeout=90, text=True,
                            stderr=subprocess.STDOUT, stdout=subprocess.PIPE)
    if result.returncode or "FAILURE IN SERVER" in result.stdout or "alloc failed" in result.stdout:
        print(result.stdout, flush=True)
        return False
    print(result.stdout.strip().splitlines()[-1], flush=True)
    return True


if not check("--test-osc") or not check("--test-live"):
    raise SystemExit("Playback or OSC self-test failed")
failed = []
for name in wanted:
    flags = ["--stress"] if name == "cover-charge" else []
    if not check("--test-live", "--test-meter", *flags, name):
        failed.append(name)
if failed:
    raise SystemExit("Failed scores " + ", ".join(failed))
print(f"{len(wanted)} live playback checks passed")
