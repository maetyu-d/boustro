"""Check original snapshot decoding against the original engine's evolved grid."""
from collections import defaultdict
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from boustro.files import authored, load, snapshot, write

app = ROOT / "dist/boustro Native.app/Contents/MacOS/boustro"
catalog = json.loads((ROOT / "iplug/catalog.json").read_text())
with TemporaryDirectory() as folder:
    command = [app, "--check", "--legacy-grid", "--trace-files"]
    names = []
    for _, group in catalog:
        for _, relative, _ in group:
            path = ROOT / "examples" / relative
            engine = load(path)
            for _ in range(4):
                if engine.next_due() is None:
                    break
                engine.advance()
            names.append(path.stem)
            for prefix, obj in (("original", authored(engine)), ("snapshot", snapshot(engine))):
                dest = Path(folder) / f"{prefix}-{path.name}"
                write(dest, obj)
                command.append(dest)
    result = subprocess.run(command, check=True, capture_output=True, text=True)
    traces = defaultdict(list)
    for line in result.stdout.splitlines():
        key, _, event = line.partition(" ")
        traces[key].append(event)
    failures = []
    for name in names:
        baseline = traces["original-" + name]
        if not baseline or traces["snapshot-" + name] != baseline:
            failures.append(name)
    if failures:
        print("\n".join(line for line in result.stderr.splitlines() if "failed" in line))
        raise SystemExit(f"Snapshot mismatches: {failures}")
    print(f"{len(names)} original snapshots matched their evolved grids")
