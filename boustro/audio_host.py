"""Own one scsynth child for the lifetime of its editor's control pipe."""

import os
import signal
import subprocess
import sys
import threading


def supervise(command):
    stopped = threading.Event()

    def disconnected():
        try:
            while os.read(0, 1):
                pass
        finally:
            stopped.set()

    # Install handlers before starting scsynth. Even during startup the pipe
    # retains EOF if the editor exits before our reader is scheduled.
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stopped.set())
    threading.Thread(target=disconnected, daemon=True).start()
    if stopped.is_set():
        return 0
    child = subprocess.Popen(command, stdin=subprocess.DEVNULL)
    try:
        while child.poll() is None and not stopped.wait(0.05):
            pass
    finally:
        if child.poll() is None:
            child.kill()
        child.wait()
    return 0 if stopped.is_set() else child.returncode


if __name__ == "__main__":
    sys.exit(supervise(sys.argv[1:]))
