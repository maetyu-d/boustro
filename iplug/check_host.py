"""Verify that disconnecting the app closes only its own silent server."""
from pathlib import Path
import socket
import subprocess
import time

app = Path(__file__).resolve().parents[1] / "dist/boustro Native.app/Contents"
binary = app / "MacOS/boustro"
plugins = app / "Helpers/boustroAudio.app/Contents/Resources/plugins"
with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as probe:
    probe.bind(("127.0.0.1",0))
    address = probe.getsockname()
host = subprocess.Popen([binary, "--audio-host", "-u", str(address[1]), "-B", address[0],
                         "-i", "0", "-D", "0", "-U", plugins],
                        stdin=subprocess.PIPE)
try:
    with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as client:
        client.settimeout(.1)
        for _ in range(70):
            if host.poll() is not None:
                raise SystemExit("Host exited early")
            client.sendto(b"/status\x00,\x00\x00\x00",address)
            try:
                response, source=client.recvfrom(256)
            except socket.timeout:
                continue
            if source==address and response.startswith(b"/status.reply\x00"):
                break
        else:
            raise SystemExit("No status response")
finally:
    host.stdin.close()
    host.wait(timeout=8)
with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as check:
    check.bind(address)
print("Audio host reaped its private server after parent pipe closed")
