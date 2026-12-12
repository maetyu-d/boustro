"""Run explicitly with a local audio device. Checks server notifications for actual synths."""

import time
from pathlib import Path
from boustro.files import load
from boustro.server import Server, Transport

p = Path("examples/melody.json")
e = load(p)
s = Server(e.bindings, p.parent, managed=True)
try:
    t = Transport(e, s)
    t.start()
    deadline = time.monotonic() + 2
    while time.monotonic() < deadline:
        t.pump()
        time.sleep(0.003)
    ended = set(s.ends) & set(s.starts) - {s.group}
    assert len(ended) >= 4 and not s.errors, (s.starts, s.ends, s.errors)
    print(f"{len(ended)} synth nodes started and ended; errors={s.errors}")
finally:
    s.close()
